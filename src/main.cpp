#include "minibazuuwa/ads.hpp"

#include <array>
#include <charconv>
#include <exception>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string_view>
#include <thread>
#include <type_traits>
#include <utility>

namespace {

using namespace minibazuuwa::ads;
using Args = std::span<const std::string_view>;

constexpr std::string_view usage = R"(Usage:
  minibazu-ads --host IP --local-net-id ID --net-id ID [--port N] [--timeout-ms N] COMMAND

Commands:
  inventory [--json]                         List configured EtherCAT masters and terminals
  state                                      Read ADS and device state for the selected port
  read TYPE SIGNAL                           Read one signal
  read-many TYPE SIGNAL [TYPE SIGNAL ...]     Read multiple signals in one ADS request
  write TYPE SIGNAL VALUE                    Write one mapped output
  trigger-camera                             Send one pulse to the IDS camera output

TYPE: bool, i8, u8, i16, u16, i32, u32, f32, f64
SIGNAL: TwinCAT symbol name or @INDEX_GROUP:INDEX_OFFSET (decimal or 0x-prefixed)
Default port: 851. Inventory uses the I/O server on port 300.
)";

template<class T>
T number(std::string_view text, bool allow_hex = false) {
    T value{};
    int base = 10;
    if (allow_hex && (text.starts_with("0x") || text.starts_with("0X"))) {
        base = 16;
        text.remove_prefix(2);
    }
    const auto* begin = text.data();
    const auto* end = begin + text.size();
    const auto result = [&] {
        if constexpr (std::is_integral_v<T>) {
            return std::from_chars(begin, end, value, base);
        } else {
            return std::from_chars(begin, end, value);
        }
    }();
    if (result.ec != std::errc{} || result.ptr != end) {
        throw std::invalid_argument("Invalid numeric value: " + std::string(text));
    }
    return value;
}

Type parse_type(std::string_view text) {
    static constexpr std::array names{
        std::pair{"bool", Type::boolean}, std::pair{"i8", Type::int8},
        std::pair{"u8", Type::uint8}, std::pair{"i16", Type::int16},
        std::pair{"u16", Type::uint16}, std::pair{"i32", Type::int32},
        std::pair{"u32", Type::uint32}, std::pair{"f32", Type::real32},
        std::pair{"f64", Type::real64},
    };
    for (const auto& [name, type] : names) {
        if (text == name) {
            return type;
        }
    }
    throw std::invalid_argument("Unknown signal type: " + std::string(text));
}

Signal parse_signal(std::string_view type, std::string_view location, Direction direction) {
    const auto wire_type = parse_type(type);
    if (!location.starts_with('@')) {
        return {std::string(location), wire_type, direction};
    }
    location.remove_prefix(1);
    const auto colon = location.find(':');
    if (colon == location.npos) {
        throw std::invalid_argument("An ADS address is @INDEX_GROUP:INDEX_OFFSET");
    }
    return {Address{number<std::uint32_t>(location.substr(0, colon), true),
                    number<std::uint32_t>(location.substr(colon + 1), true)},
            wire_type, direction};
}

Value parse_value(Type type, std::string_view text) {
    switch (type) {
    case Type::boolean:
        if (text == "true" || text == "1") {
            return true;
        }
        if (text == "false" || text == "0") {
            return false;
        }
        throw std::invalid_argument("Expected true, false, 0, or 1");
    case Type::int8:   return number<std::int8_t>(text);
    case Type::uint8:  return number<std::uint8_t>(text);
    case Type::int16:  return number<std::int16_t>(text);
    case Type::uint16: return number<std::uint16_t>(text);
    case Type::int32:  return number<std::int32_t>(text);
    case Type::uint32: return number<std::uint32_t>(text);
    case Type::real32: return number<float>(text);
    case Type::real64: return number<double>(text);
    }
    throw std::invalid_argument("Unknown signal type");
}

void print_value(const Value& value) {
    std::visit([](auto item) {
        using T = decltype(item);
        if constexpr (std::is_floating_point_v<T>) {
            std::cout << std::setprecision(std::numeric_limits<T>::max_digits10) << item;
        } else if constexpr (std::is_same_v<T, bool>) {
            std::cout << std::boolalpha << item;
        } else {
            std::cout << +item;
        }
    }, value);
}

std::string_view terminal_name(const Terminal& terminal) {
    if (terminal.vendor == 2) {
        switch (terminal.product) {
        case 0x1b963052: return "EL7062";
        case 0x03f63052: return "EL1014";
        case 0x10063052: return "EL4102";
        case 0x0c5c3052: return "EL3164";
        case 0x07d43052: return "EL2004";
        }
    }
    return "";
}

void print_inventory(const std::vector<EthercatMaster>& masters) {
    std::cout << "EtherCAT masters: " << masters.size() << '\n';
    for (const auto& master : masters) {
        std::cout << master.name << " (" << master.net_id << ")\n";
        for (const auto& terminal : master.terminals) {
            std::cout << "  " << terminal.address << ' ' << terminal_name(terminal)
                      << " vendor=0x" << std::hex << terminal.vendor
                      << " product=0x" << terminal.product << " revision=0x" << terminal.revision
                      << " state=0x" << +terminal.state << " link=0x" << +terminal.link << std::dec << '\n';
        }
    }
}

void json_string(std::string_view text) {
    constexpr std::string_view hex = "0123456789abcdef";
    std::cout << '"';
    for (const unsigned char character : text) {
        if (character == '"' || character == '\\') {
            std::cout << '\\' << character;
        } else if (character < 0x20) {
            std::cout << "\\u00" << hex[character >> 4] << hex[character & 0xf];
        } else {
            std::cout << character;
        }
    }
    std::cout << '"';
}

void print_inventory_json(const std::vector<EthercatMaster>& masters) {
    std::cout << '[';
    bool first_master = true;
    for (const auto& master : masters) {
        if (!std::exchange(first_master, false)) {
            std::cout << ',';
        }
        std::cout << "{\"device_id\":" << master.device_id << ",\"name\":";
        json_string(master.name);
        std::cout << ",\"net_id\":";
        json_string(master.net_id);
        std::cout << ",\"terminals\":[";
        bool first_terminal = true;
        for (const auto& terminal : master.terminals) {
            if (!std::exchange(first_terminal, false)) {
                std::cout << ',';
            }
            std::cout << "{\"address\":" << terminal.address << ",\"model\":";
            json_string(terminal_name(terminal));
            std::cout << ",\"vendor\":" << terminal.vendor << ",\"product\":" << terminal.product
                      << ",\"revision\":" << terminal.revision << ",\"state\":" << +terminal.state
                      << ",\"link\":" << +terminal.link << '}';
        }
        std::cout << "]}";
    }
    std::cout << "]\n";
}

void trigger_camera(const Endpoint& endpoint) {
    using namespace std::chrono_literals;
    const Signal camera{"GVL_IO.bTriggerCamera", Type::boolean, Direction::output};
    Client plc(endpoint);
    if (plc.state().ads != 5 || std::get<bool>(plc.read(camera))) {
        throw std::invalid_argument("The PLC must be running with the camera output low");
    }
    const auto reset = [&](Client& client) {
        client.write(camera, false);
        if (std::get<bool>(client.read(camera))) {
            throw std::runtime_error("The camera output still reads high");
        }
    };
    try {
        plc.write(camera, true);
        std::this_thread::sleep_for(100ms);
        reset(plc);
    } catch (...) {
        // Reconnect after a failure, but never repeat the rising edge.
        try {
            Client recovery(endpoint);
            reset(recovery);
        } catch (const std::exception& error) {
            std::cerr << "Could not reset camera output: " << error.what() << '\n';
        }
        throw;
    }
}

int run(Args args) {
    Endpoint endpoint{"", "", "", 851};
    while (!args.empty() && args.front().starts_with("--")) {
        const auto option = args.front();
        if (option == "--help") {
            std::cout << usage;
            return 0;
        }
        if (args.size() < 2) {
            throw std::invalid_argument("Missing value for " + std::string(option));
        }
        const auto value = args[1];
        if (option == "--host") {
            endpoint.host = value;
        } else if (option == "--local-net-id") {
            endpoint.local_net_id = value;
        } else if (option == "--net-id") {
            endpoint.target_net_id = value;
        } else if (option == "--port") {
            endpoint.port = number<std::uint16_t>(value);
        } else if (option == "--timeout-ms") {
            endpoint.timeout = std::chrono::milliseconds(number<std::uint32_t>(value));
        } else {
            throw std::invalid_argument("Unknown option: " + std::string(option));
        }
        args = args.subspan(2);
    }
    if (args.empty() || endpoint.host.empty() || endpoint.local_net_id.empty() || endpoint.target_net_id.empty()) {
        throw std::invalid_argument("An endpoint and command are required; see --help");
    }
    const auto command = args.front();
    args = args.subspan(1);
    if (command == "inventory" && (args.empty() || (args.size() == 1 && args.front() == "--json"))) {
        const auto masters = inventory(endpoint);
        if (args.empty()) {
            print_inventory(masters);
        } else {
            print_inventory_json(masters);
        }
    } else if (command == "state" && args.empty()) {
        const auto state = Client(endpoint).state();
        std::cout << "ADS state: " << state.ads << "\nDevice state: " << state.device << '\n';
    } else if (command == "read" && args.size() == 2) {
        const auto signal = parse_signal(args[0], args[1], Direction::input);
        print_value(Client(endpoint).read(signal));
        std::cout << '\n';
    } else if (command == "read-many" && args.size() >= 2 && args.size() % 2 == 0) {
        std::vector<Signal> signals;
        for (std::size_t index = 0; index < args.size(); index += 2) {
            signals.push_back(parse_signal(args[index], args[index + 1], Direction::input));
        }
        const auto values = Client(endpoint).read_many(signals);
        for (std::size_t index = 0; index < values.size(); ++index) {
            std::cout << args[index * 2 + 1] << '\t';
            print_value(values[index]);
            std::cout << '\n';
        }
    } else if (command == "write" && args.size() == 3) {
        const auto signal = parse_signal(args[0], args[1], Direction::output);
        const auto value = parse_value(signal.type, args[2]);
        Client(endpoint).write(signal, value);
        std::cout << "Output write acknowledged by ADS\n";
    } else if (command == "trigger-camera" && args.empty()) {
        trigger_camera(endpoint);
        std::cout << "Camera trigger sent and output restored low\n";
    } else {
        throw std::invalid_argument("Invalid command or arguments; see --help");
    }
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        std::vector<std::string_view> args(argv + 1, argv + argc);
        return run(args);
    } catch (const std::exception& error) {
        std::cerr << "minibazu-ads: " << error.what() << '\n';
        return 1;
    }
}
