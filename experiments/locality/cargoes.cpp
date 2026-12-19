// Maximum cargo weight held at the same time for half-open bookings.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <functional>
#include <iostream>
#include <queue>
#include <string>
#include <utility>
#include <vector>

struct Booking {
    std::uint32_t start, stop;
    std::int32_t weight;
};

static bool read_number(std::uint32_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

static std::int64_t peak(std::vector<Booking>& rows) {
    std::int64_t load = 0, best = 0;
    using Event = std::pair<std::uint32_t, std::int32_t>;
#ifdef SWEEP
    // Negative changes precede positive changes at the same time.
    std::vector<Event> events;
    events.reserve(2 * rows.size());
    for (const auto& r : rows) {
        events.emplace_back(r.start, r.weight);
        events.emplace_back(r.stop, -r.weight);
    }
    std::sort(events.begin(), events.end());
    for (const auto& event : events) {
        load += event.second;
        best = std::max(best, load);
    }
#else
    std::sort(rows.begin(), rows.end(), [](const Booking& a, const Booking& b) {
        return a.start < b.start;
    });
    std::priority_queue<Event, std::vector<Event>, std::greater<>> active;
    for (const auto& r : rows) {
        while (!active.empty() && active.top().first <= r.start) {
            load -= active.top().second;
            active.pop();
        }
        active.emplace(r.stop, r.weight);
        load += r.weight;
        best = std::max(best, load);
    }
#endif
    return best;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::uint32_t n, state, span, mixed;
    if (!read_number(n) || !read_number(state) || !read_number(span) || !read_number(mixed) ||
        n < 1 || n > 65536 || span < 1 || span > 8192 || mixed > 1)
        return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto next = [&] { return state = state * 1664525u + 1013904223u; };
    std::vector<Booking> rows;
    rows.reserve(n);
    for (std::uint32_t i = 0; i < n; ++i) {
        const auto x = next();
        const auto start = i / 4;
        rows.push_back({start, start + 1 + (x >> 19) % span, 524288 + std::int32_t(x & 524287)});
    }
    if (mixed) {
        for (auto i = n - 1; i > 0; --i) std::swap(rows[i], rows[next() % (i + 1)]);
    }
    std::cout << peak(rows) << '\n';
}
