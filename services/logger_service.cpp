#include <iostream>
#include <string>
#include <chrono>
#include <ctime>
#include <vector>

class LoggerService {
public:
    enum class Level { INFO, WARN, ERROR };

    void log(Level level, const std::string& message) {
        auto now = std::chrono::system_clock::now();
        std::time_t t = std::chrono::system_clock::to_time_t(now);

        const char* tag = "INFO";
        if (level == Level::WARN)  tag = "WARN";
        if (level == Level::ERROR) tag = "ERROR";

        std::cout << "[" << std::ctime(&t) << "] "
                  << "[" << tag << "] " << message << "\n";
        entries_++;
    }

    void summary() const {
        std::cout << "[LoggerService] Total entries logged: " << entries_ << "\n";
    }

private:
    int entries_ = 0;
};

int main() {
    LoggerService logger;
    logger.log(LoggerService::Level::INFO,  "System boot sequence initiated.");
    logger.log(LoggerService::Level::WARN,  "Disk usage above 80%.");
    logger.log(LoggerService::Level::ERROR, "Failed to reach upstream API.");
    logger.summary();
    return 0;
}
