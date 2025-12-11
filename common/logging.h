#pragma once
#include <iostream>
#include <string>

namespace forgeops {
namespace log {

enum class Level { DEBUG, INFO, WARN, ERROR };

inline void write(Level level, const std::string& service, const std::string& msg) {
    const char* tag = "DEBUG";
    if (level == Level::INFO)  tag = "INFO";
    if (level == Level::WARN)  tag = "WARN";
    if (level == Level::ERROR) tag = "ERROR";
    std::cout << "[" << tag << "] [" << service << "] " << msg << "\n";
}

}  // namespace log
}  // namespace forgeops
