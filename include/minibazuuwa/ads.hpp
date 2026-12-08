#pragma once

#include <chrono>
#include <cstdint>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

namespace minibazuuwa::ads {

struct Endpoint {
    std::string host;
    std::string local_net_id;
    std::string target_net_id;
    std::uint16_t port;
    std::chrono::milliseconds timeout{1500};
};

struct Address {
    std::uint32_t group;
    std::uint32_t offset;
};

enum class Type { boolean, int8, uint8, int16, uint16, int32, uint32, real32, real64 };
enum class Direction { input, output };

using Value = std::variant<bool, std::int8_t, std::uint8_t, std::int16_t, std::uint16_t,
                           std::int32_t, std::uint32_t, float, double>;

struct Signal {
    // A symbolic TwinCAT name or the IndexGroup/IndexOffset shown in ADS Info.
    std::variant<std::string, Address> location;
    Type type;
    Direction direction{Direction::input};
};

class Error : public std::runtime_error {
public:
    Error(std::string operation, std::uint32_t code);
    std::uint32_t code() const noexcept;

private:
    std::uint32_t code_;
};

struct State {
    std::uint16_t ads;
    std::uint16_t device;
};

struct Terminal {
    std::uint16_t address;
    std::uint32_t vendor;
    std::uint32_t product;
    std::uint32_t revision;
    std::uint32_t serial;
    std::uint8_t state;
    std::uint8_t link;
};

struct EthercatMaster {
    std::uint16_t device_id;
    std::string name;
    std::string net_id;
    std::vector<Terminal> terminals;
};

class Client {
public:
    explicit Client(Endpoint endpoint);
    ~Client();

    Client(const Client&) = delete;
    Client& operator=(const Client&) = delete;

    State state() const;
    Value read(const Signal& signal);
    std::vector<Value> read_many(std::span<const Signal> signals);
    void write(const Signal& signal, const Value& value);

private:
    class Impl;
    std::unique_ptr<Impl> impl_;
};

// Uses the PLC's E/A Server (AMS 300) and the discovered EtherCAT masters.
std::vector<EthercatMaster> inventory(const Endpoint& controller);

}  // namespace minibazuuwa::ads
