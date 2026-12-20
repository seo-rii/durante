// Maintain the room keys in LRU order or discard superseded requests from a FIFO.
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, capacity, window, state;
    if (!number(n) || !number(capacity) || !number(window) || !number(state) ||
        !n || n > 524288 || !capacity || capacity > n || !window || window > n || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    uint32_t held = 0;
#ifdef QUEUE
    std::vector<uint32_t> latest(n + 1), history;
    history.reserve(n);
    uint32_t head = 0;
    auto request = [&](uint32_t room) {
        bool issue = latest[room] == 0;
        if (issue && held == capacity) {
            // Each held room has exactly one live request in the remaining queue.
            while (latest[history[head]] != head + 1) ++head;
            latest[history[head++]] = 0;
        } else if (issue) {
            ++held;
        }
        history.push_back(room);
        latest[room] = history.size();
        return issue;
    };
#else
    // Room zero links the oldest and newest entries of a circular list.
    struct Link { uint32_t older, newer; };
    std::vector<Link> links(n + 1);
    auto remove = [&](uint32_t room) {
        auto [older, newer] = links[room];
        links[older].newer = newer;
        links[newer].older = older;
        links[room] = {};
    };
    auto request = [&](uint32_t room) {
        bool issue = links[room].older == 0 && links[0].newer != room;
        if (!issue) remove(room);
        else if (held == capacity) remove(links[0].newer);
        else ++held;
        uint32_t last = links[0].older;
        links[room] = {last, 0};
        links[last].newer = room;
        links[0].older = room;
        return issue;
    };
#endif
    uint32_t issues = 0;
    uint64_t weighted = 0;
    for (uint32_t i = 1; i <= n; ++i) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        uint32_t width = (state & 7) ? window : n;
        uint32_t room = 1 + ((uint64_t(state >> 3) * width) >> 29);
        if (request(room)) {
            ++issues;
            // The total is at most n * n * (n + 1) / 2.
            weighted += uint64_t(i) * room;
        }
    }
    std::cout << issues << ' ' << weighted << '\n';
}
