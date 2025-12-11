#pragma once
#include <string>

namespace forgeops {
namespace config {

const std::string APP_NAME = "ForgeOps";
const std::string VERSION = "0.1.0";
const int DEFAULT_PORT = 8080;
const int MAX_CONNECTIONS = 256;

inline std::string get_env(const std::string& key, const std::string& fallback) {
    const char* val = std::getenv(key.c_str());
    return val ? std::string(val) : fallback;
}

}  // namespace config
}  // namespace forgeops
