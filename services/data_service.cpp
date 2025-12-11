#include <iostream>
#include <string>
#include <vector>

struct Record {
    int id;
    std::string payload;
};

class DataService {
public:
    // BUG: allocates with new but never calls delete — intentional leak.
    void ingest(int id, const std::string& payload) {
        Record* rec = new Record();
        rec->id = id;
        rec->payload = payload;
        std::cout << "[DataService] Ingested record " << rec->id
                  << ": " << rec->payload << "\n";
    }

    void status() const {
        std::cout << "[DataService] Service is running.\n";
    }
};

int main() {
    DataService svc;
    svc.ingest(1, "sensor-reading-alpha");
    svc.ingest(2, "sensor-reading-beta");
    svc.ingest(3, "sensor-reading-gamma");
    svc.status();
    return 0;
}
