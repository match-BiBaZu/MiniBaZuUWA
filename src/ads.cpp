#include "minibazuuwa/ads.hpp"

#include <AdsDevice.h>
#include <AdsLib.h>

#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <limits>
#include <mutex>
#include <sstream>
#include <string_view>
#include <type_traits>
#include <unordered_map>
#include <utility>

namespace minibazuuwa::ads {
namespace {

using Bytes = std::vector<std::uint8_t>;
using ByteView = std::span<const std::uint8_t>;

constexpr std::uint16_t io_port = 300;
constexpr std::uint16_t ethercat_port = 65535;
constexpr std::uint16_t ethercat_device_type = 94;
constexpr std::uint32_t io_devices = 0x5000;
constexpr std::size_t batch_limit = 128;

bool is_input_image(std::uint32_t group) {
    return group == ADSIGRP_IOIMAGE_RWIB || group == ADSIGRP_IOIMAGE_RWIX;
}

std::string error_message(const std::string& operation, std::uint32_t code) {
    std::ostringstream message;
    message << operation << " (ADS 0x" << std::hex << code << ')';
    return message.str();
}

void check(long code, std::string operation) {
    if (code != 0) {
        throw Error(std::move(operation), static_cast<std::uint32_t>(code));
    }
}

AmsNetId parse_net_id(std::string_view text) {
    AmsNetId result{};
    bool valid = false;
    for (std::size_t i = 0; i < sizeof(result.b); ++i) {
        const auto separator = text.find('.');
        const auto part = text.substr(0, separator);
        unsigned number = 0;
        const auto [end, error] = std::from_chars(part.data(), part.data() + part.size(), number);
        const bool last = i + 1 == sizeof(result.b);
        if (error != std::errc{} || end != part.data() + part.size() || number > 255 ||
            last != (separator == text.npos)) {
            throw std::invalid_argument("AMS Net ID must have six octets");
        }
        result.b[i] = static_cast<std::uint8_t>(number);
        valid = valid || number != 0;
        if (!last) {
            text.remove_prefix(separator + 1);
        }
    }
    if (!valid) {
        throw std::invalid_argument("AMS Net ID cannot be zero");
    }
    return result;
}

void set_local_net_id(AmsNetId requested) {
    static std::mutex mutex;
    static std::array<std::uint8_t, 6> configured{};
    const auto lock = std::scoped_lock(mutex);
    if (configured == std::array<std::uint8_t, 6>{}) {
        AdsSetLocalAddress(requested);
        std::copy_n(requested.b, configured.size(), configured.begin());
    } else if (!std::equal(configured.begin(), configured.end(), requested.b)) {
        throw std::invalid_argument("The AdsLib router uses one local AMS Net ID per process");
    }
}

std::unique_ptr<AdsDevice> connect(const Endpoint& endpoint) {
    if (endpoint.host.empty() || endpoint.port == 0 || endpoint.timeout.count() < 1 ||
        endpoint.timeout.count() > std::numeric_limits<std::uint32_t>::max()) {
        throw std::invalid_argument("Invalid ADS endpoint or timeout");
    }
    const auto target = parse_net_id(endpoint.target_net_id);
    set_local_net_id(parse_net_id(endpoint.local_net_id));
    try {
        auto device = std::make_unique<AdsDevice>(endpoint.host, target, endpoint.port);
        if (device->GetLocalPort() == 0) {
            throw std::runtime_error("Could not allocate a local ADS port");
        }
        device->SetTimeout(static_cast<std::uint32_t>(endpoint.timeout.count()));
        return device;
    } catch (const AdsException& error) {
        throw Error("Open ADS connection to " + endpoint.host,
                    static_cast<std::uint32_t>(error.errorCode));
    }
}

template<class UInt>
UInt little_endian(ByteView bytes) {
    static_assert(std::is_unsigned_v<UInt>);
    if (bytes.size() < sizeof(UInt)) {
        throw std::runtime_error("Truncated ADS response");
    }
    UInt value = 0;
    for (std::size_t i = 0; i < sizeof(UInt); ++i) {
        value |= static_cast<UInt>(bytes[i]) << (8 * i);
    }
    return value;
}

template<class UInt>
void append_little_endian(Bytes& bytes, UInt value) {
    static_assert(std::is_unsigned_v<UInt>);
    for (std::size_t i = 0; i < sizeof(UInt); ++i) {
        bytes.push_back(static_cast<std::uint8_t>(value >> (8 * i)));
    }
}

struct TypeInfo {
    std::uint32_t size;
    std::uint32_t ads_type;
    std::size_t variant_index;
};

TypeInfo type_info(Type type) {
    switch (type) {
    case Type::boolean: return {1, 33, 0};  // ADST_BIT
    case Type::int8:    return {1, 16, 1};
    case Type::uint8:   return {1, 17, 2};
    case Type::int16:   return {2, 2, 3};
    case Type::uint16:  return {2, 18, 4};
    case Type::int32:   return {4, 3, 5};
    case Type::uint32:  return {4, 19, 6};
    case Type::real32:  return {4, 4, 7};
    case Type::real64:  return {8, 5, 8};
    }
    throw std::invalid_argument("Unknown signal type");
}

Value decode(Type type, ByteView bytes) {
    switch (type) {
    case Type::boolean: return little_endian<std::uint8_t>(bytes) != 0;
    case Type::int8:    return std::bit_cast<std::int8_t>(little_endian<std::uint8_t>(bytes));
    case Type::uint8:   return little_endian<std::uint8_t>(bytes);
    case Type::int16:   return std::bit_cast<std::int16_t>(little_endian<std::uint16_t>(bytes));
    case Type::uint16:  return little_endian<std::uint16_t>(bytes);
    case Type::int32:   return std::bit_cast<std::int32_t>(little_endian<std::uint32_t>(bytes));
    case Type::uint32:  return little_endian<std::uint32_t>(bytes);
    case Type::real32:  return std::bit_cast<float>(little_endian<std::uint32_t>(bytes));
    case Type::real64:  return std::bit_cast<double>(little_endian<std::uint64_t>(bytes));
    }
    throw std::invalid_argument("Unknown signal type");
}

Bytes encode(Type type, const Value& value) {
    if (value.index() != type_info(type).variant_index) {
        throw std::invalid_argument("Output value type does not match signal type");
    }
    Bytes bytes;
    std::visit([&](auto item) {
        using T = decltype(item);
        if constexpr (std::is_same_v<T, bool>) {
            bytes.push_back(item ? 1 : 0);
        } else if constexpr (std::is_floating_point_v<T>) {
            if (!std::isfinite(item)) {
                throw std::invalid_argument("Output value must be finite");
            }
            using Bits = std::conditional_t<sizeof(T) == 4, std::uint32_t, std::uint64_t>;
            append_little_endian(bytes, std::bit_cast<Bits>(item));
        } else {
            using Bits = std::make_unsigned_t<T>;
            append_little_endian(bytes, static_cast<Bits>(item));
        }
    }, value);
    return bytes;
}

Bytes read_bytes(const AdsDevice& device, Address address, std::uint32_t size, bool exact = true) {
    Bytes bytes(size);
    std::uint32_t bytes_read = 0;
    check(device.ReadReqEx2(address.group, address.offset, bytes.size(), bytes.data(), &bytes_read),
          "Read index group " + std::to_string(address.group) + " offset " + std::to_string(address.offset));
    if (bytes_read > size || (exact && bytes_read != size)) {
        throw std::runtime_error("Unexpected ADS read length");
    }
    bytes.resize(bytes_read);
    return bytes;
}

std::string format_net_id(ByteView bytes) {
    std::ostringstream text;
    for (std::size_t i = 0; i < bytes.size(); ++i) {
        if (i) {
            text << '.';
        }
        text << unsigned(bytes[i]);
    }
    return text.str();
}

std::vector<Terminal> terminal_list(const AdsDevice& master) {
    const auto count = little_endian<std::uint16_t>(read_bytes(master, {0x06, 0}, 2));
    if (count == 0) {
        return {};
    }
    const auto addresses = read_bytes(master, {0x07, 0}, 2u * count);
    const auto states = read_bytes(master, {0x09, 0}, 2u * count);
    std::vector<Terminal> terminals;
    terminals.reserve(count);
    for (unsigned i = 0; i < count; ++i) {
        const auto address = little_endian<std::uint16_t>(ByteView(addresses).subspan(2 * i));
        const auto identity = read_bytes(master, {0x11, address}, 16);
        const ByteView fields(identity);
        terminals.push_back({address, little_endian<std::uint32_t>(fields),
                             little_endian<std::uint32_t>(fields.subspan(4)),
                             little_endian<std::uint32_t>(fields.subspan(8)),
                             little_endian<std::uint32_t>(fields.subspan(12)),
                             states[2 * i], states[2 * i + 1]});
    }
    return terminals;
}

}  // namespace

Error::Error(std::string operation, std::uint32_t code)
    : std::runtime_error(error_message(operation, code)), code_(code) {}

std::uint32_t Error::code() const noexcept { return code_; }

class Client::Impl {
public:
    explicit Impl(const Endpoint& endpoint) : device(connect(endpoint)) {}

    struct Binding {
        AdsHandle handle;
        std::uint32_t wire_size;
        std::uint32_t ads_type;
        bool read_only;
    };

    Address address(const Signal& signal) {
        if (const auto* direct = std::get_if<Address>(&signal.location)) {
            if (signal.direction == Direction::output && is_input_image(direct->group)) {
                throw std::invalid_argument("Input image addresses are read-only in this client");
            }
            return *direct;
        }
        const auto& name = std::get<std::string>(signal.location);
        if (name.empty() || name.find('\0') != std::string::npos || name.size() > 1024) {
            throw std::invalid_argument("Invalid TwinCAT symbol name");
        }
        auto entry = symbols.find(name);
        if (entry == symbols.end()) {
            entry = symbols.emplace(name, bind(name)).first;
        }
        const auto& binding = entry->second;
        const auto expected = type_info(signal.type);
        const bool bit = signal.type == Type::boolean && binding.wire_size == 0;
        if (binding.ads_type != expected.ads_type || (binding.wire_size != expected.size && !bit)) {
            throw std::invalid_argument("TwinCAT type does not match requested type for " + name);
        }
        if (signal.direction == Direction::output && binding.read_only) {
            throw std::invalid_argument("TwinCAT marks " + name + " as read-only");
        }
        return {ADSIGRP_SYM_VALBYHND, *binding.handle};
    }

    void on_symbol_error(const Error& error) {
        if (error.code() == ADSERR_DEVICE_SYMBOLVERSIONINVALID || error.code() == ADSERR_DEVICE_SYMBOLNOTFOUND ||
            error.code() == ADSERR_DEVICE_NOTIFYHNDINVALID) {
            symbols.clear();
        }
    }

    const std::unique_ptr<AdsDevice> device;
    mutable std::mutex mutex;

private:
    Binding bind(const std::string& name) {
        Bytes info(4096);
        std::uint32_t length = 0;
        check(device->ReadWriteReqEx2(ADSIGRP_SYM_INFOBYNAMEEX, 0, info.size(), info.data(),
                                     name.size() + 1, name.c_str(), &length),
              "Read symbol metadata for " + name);
        if (length < sizeof(AdsSymbolEntry) || length > info.size()) {
            throw std::runtime_error("Truncated symbol metadata for " + name);
        }
        const ByteView fields(info.data(), length);
        const auto entry_length = little_endian<std::uint32_t>(fields);
        if (entry_length < sizeof(AdsSymbolEntry) || entry_length > length) {
            throw std::runtime_error("Malformed symbol entry for " + name);
        }
        const auto size = little_endian<std::uint32_t>(fields.subspan(12));
        const auto type = little_endian<std::uint32_t>(fields.subspan(16));
        const auto flags = little_endian<std::uint32_t>(fields.subspan(20));
        try {
            const auto group = little_endian<std::uint32_t>(fields.subspan(4));
            return {device->GetHandle(name), size, type,
                    (flags & ADSSYMBOLFLAG_READONLY) != 0 || is_input_image(group)};
        } catch (const AdsException& error) {
            throw Error("Resolve TwinCAT symbol " + name, static_cast<std::uint32_t>(error.errorCode));
        }
    }

    // AdsHandles must be released before device is destroyed.
    std::unordered_map<std::string, Binding> symbols;
};

Client::Client(Endpoint endpoint) : impl_(std::make_unique<Impl>(endpoint)) {}
Client::~Client() = default;

State Client::state() const {
    const auto lock = std::scoped_lock(impl_->mutex);
    State state{};
    check(AdsSyncReadStateReqEx(impl_->device->GetLocalPort(), &impl_->device->m_Addr,
                               &state.ads, &state.device), "Read ADS state");
    return state;
}

Value Client::read(const Signal& signal) {
    const auto lock = std::scoped_lock(impl_->mutex);
    try {
        const auto address = impl_->address(signal);
        return decode(signal.type, read_bytes(*impl_->device, address, type_info(signal.type).size));
    } catch (const Error& error) {
        impl_->on_symbol_error(error);
        throw;
    }
}

std::vector<Value> Client::read_many(std::span<const Signal> signals) {
    if (signals.empty()) {
        return {};
    }
    if (signals.size() > batch_limit) {
        throw std::invalid_argument("Read batches support up to 128 signals");
    }
    const auto lock = std::scoped_lock(impl_->mutex);
    try {
        Bytes requests;
        requests.reserve(signals.size() * 12);
        std::size_t response_size = signals.size() * 4;
        for (const auto& signal : signals) {
            const auto address = impl_->address(signal);
            const auto size = type_info(signal.type).size;
            append_little_endian(requests, address.group);
            append_little_endian(requests, address.offset);
            append_little_endian(requests, size);
            response_size += size;
        }
        Bytes response(response_size);
        std::uint32_t bytes_read = 0;
        check(impl_->device->ReadWriteReqEx2(ADSIGRP_SUMUP_READ, static_cast<std::uint32_t>(signals.size()),
                                            response.size(), response.data(), requests.size(), requests.data(),
                                            &bytes_read), "Read ADS signal batch");
        const ByteView bytes(response.data(), std::min<std::size_t>(bytes_read, response.size()));
        if (bytes.size() < signals.size() * 4 || bytes_read > response.size()) {
            throw std::runtime_error("Truncated ADS batch results");
        }
        for (std::size_t i = 0; i < signals.size(); ++i) {
            check(little_endian<std::uint32_t>(bytes.subspan(i * 4)),
                  "Read batch signal " + std::to_string(i));
        }
        if (bytes_read != response.size()) {
            throw std::runtime_error("Unexpected ADS batch data length");
        }
        std::vector<Value> values;
        values.reserve(signals.size());
        auto offset = signals.size() * 4;
        for (const auto& signal : signals) {
            const auto size = type_info(signal.type).size;
            values.push_back(decode(signal.type, bytes.subspan(offset, size)));
            offset += size;
        }
        return values;
    } catch (const Error& error) {
        impl_->on_symbol_error(error);
        throw;
    }
}

void Client::write(const Signal& signal, const Value& value) {
    if (signal.direction != Direction::output) {
        throw std::invalid_argument("Write requires an output signal");
    }
    const auto bytes = encode(signal.type, value);
    const auto lock = std::scoped_lock(impl_->mutex);
    try {
        const auto address = impl_->address(signal);
        check(impl_->device->WriteReqEx(address.group, address.offset, bytes.size(), bytes.data()),
              "Write ADS output");
    } catch (const Error& error) {
        impl_->on_symbol_error(error);
        throw;
    }
}

std::vector<EthercatMaster> inventory(const Endpoint& controller) {
    auto endpoint = controller;
    endpoint.port = io_port;
    const auto server = connect(endpoint);
    const auto count = little_endian<std::uint32_t>(read_bytes(*server, {io_devices, 2}, 4));
    if (count == 0) {
        return {};
    }
    if (count > std::numeric_limits<std::uint16_t>::max()) {
        throw std::runtime_error("Invalid ADS I/O device count");
    }
    const auto ids = read_bytes(*server, {io_devices, 1}, 2 * (count + 1));
    if (little_endian<std::uint16_t>(ids) != count) {
        throw std::runtime_error("ADS device list changed while reading");
    }
    std::vector<EthercatMaster> result;
    for (unsigned i = 1; i <= count; ++i) {
        const auto id = little_endian<std::uint16_t>(ByteView(ids).subspan(2 * i));
        const auto group = io_devices + id;
        if (little_endian<std::uint16_t>(read_bytes(*server, {group, 7}, 2)) != ethercat_device_type) {
            continue;
        }
        const auto name = read_bytes(*server, {group, 1}, 254, false);
        const auto terminator = std::find(name.begin(), name.end(), 0);
        endpoint.target_net_id = format_net_id(read_bytes(*server, {group, 5}, 6));
        endpoint.port = ethercat_port;
        const auto master = connect(endpoint);
        result.push_back({id, std::string(name.begin(), terminator), endpoint.target_net_id,
                          terminal_list(*master)});
    }
    return result;
}

}  // namespace minibazuuwa::ads
