#include <iostream>
#include <string>
#include <map>

class AuthService {
public:
    bool authenticate(const std::string& user, const std::string& token) {
        auto it = token_store_.find(user);
        if (it != token_store_.end() && it->second == token) {
            std::cout << "[AuthService] User '" << user << "' authenticated.\n";
            return true;
        }
        std::cout << "[AuthService] Authentication failed for '" << user << "'.\n";
        return false;
    }

    void register_user(const std::string& user, const std::string& token) {
        token_store_[user] = token;
        std::cout << "[AuthService] Registered user '" << user << "'.\n";
    }

private:
    std::map<std::string, std::string> token_store_;
};

int main() {
    AuthService auth;
    auth.register_user("alice", "secret-token-42");
    auth.authenticate("alice", "secret-token-42");
    auth.authenticate("bob", "wrong-token");
    return 0;
}
