#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <queue>
#include <sstream>
#include <string>
#include <vector>
#include <windows.h>
#include <psapi.h>

using namespace std;
using Clock = chrono::steady_clock;

enum class RunMode {
    NETGAP,
    DFOM_SEQ,
    DFOM_IDX,
    DFOM_BOUND,
    DFOM_FULL
};

struct SeqSupp {
    int seq_id;
    int supp;
};

class SeqSupportReader {
    vector<unsigned char>::const_iterator current;
    vector<unsigned char>::const_iterator end;
    int seq_id = 0;

    unsigned read_integer() {
        unsigned byte = *current++;
        unsigned value = byte & 0x7f;
        for (unsigned shift = 7; byte & 0x80; shift += 7) {
            byte = *current++;
            value |= (byte & 0x7f) << shift;
        }
        return value;
    }

public:
    explicit SeqSupportReader(const vector<unsigned char> &bytes)
        : current(bytes.begin()), end(bytes.end()) {}

    bool has_next() const {
        return current != end;
    }

    bool next(SeqSupp &entry) {
        if (!has_next()) return false;
        seq_id += (int)read_integer();
        entry = {seq_id, (int)read_integer()};
        return true;
    }
};

struct SeqSupports {
    vector<unsigned char> bytes;
    int last_seq_id = 0;

    void clear() {
        bytes.clear();
        last_seq_id = 0;
    }

    void append(int seq_id, int support) {
        append_integer((unsigned)(seq_id - last_seq_id));
        append_integer((unsigned)support);
        last_seq_id = seq_id;
    }

    SeqSupportReader reader() const {
        return SeqSupportReader(bytes);
    }

private:
    void append_integer(unsigned value) {
        while (value >= 0x80) {
            bytes.push_back((unsigned char)((value & 0x7f) | 0x80));
            value >>= 7;
        }
        bytes.push_back((unsigned char)value);
    }
};

struct LevelPattern {
    string pattern;
    int total_supp;
    double util_sum;
    SeqSupports seq_supps;
};

struct Candidate {
    string pattern;
    int idxA;
    int idxB;
};

struct TopKItem {
    string pattern;
    int support;
    double avg_util;
};

// Quantize average-utility to 1e-9 precision so 0.3+0.3+0.3 == 0.9 and
// strict weak ordering holds cleanly in priority_queue and sort.
inline double quantize_au(long long supp, double util_sum, int len) {
    long double raw = ((long double)supp * (long double)util_sum) / (long double)len;
    return (double)(roundl(raw * 1e9L) * 1e-9L);
}

// Min-heap comparator: worst item (lowest avg_util; on tie, lowest support;
// on tie, lexicographically largest pattern) sits on top.
struct WorseOnTop {
    bool operator()(const TopKItem &a, const TopKItem &b) const {
        if (a.avg_util != b.avg_util) return a.avg_util > b.avg_util;
        if (a.support != b.support) return a.support > b.support;
        return a.pattern < b.pattern;
    }
};

inline bool is_better_item(const TopKItem &cand, const TopKItem &worst) {
    if (cand.avg_util != worst.avg_util) return cand.avg_util > worst.avg_util;
    if (cand.support != worst.support) return cand.support > worst.support;
    return cand.pattern < worst.pattern;
}

struct NetRange {
    int first = 0;
    int past_last = 0;
};

struct NetNode {
    int name;
    int min_leave, max_leave;
    NetRange parents;
    NetRange children;
    bool used = false;
    bool toleave = true;
};

struct Metrics {
    double total_ms = 0.0;
    double read_ms = 0.0;
    double index_ms = 0.0;
    double intersect_ms = 0.0;
    double peak_ram_mb = 0.0;
    long long candidates_generated = 0;
    long long pruned_global = 0;
    long long pruned_seq = 0;
    long long early_stops = 0;
    long long seq_counter_calls = 0;
    long long pos_checks = 0;
};

// Database & parameters
vector<string> sDB;
int max_seq_len = 0;
int mingap = 0, maxgap = 0, top_k = 10;
RunMode run_mode = RunMode::DFOM_FULL;
bool quiet_mode = false;
bool json_mode = false;
string trace_pattern = "";
int trace_seq = -1;
int trace_max_nodes = 300;
int trace_focus_pos = -1;
int trace_focus_occ = -1;
int trace_max_occ = 2000;
bool use_minau_mode = false;
double minau_threshold = 0.0;
string util_spec = "dna";

// Utility table & active max utility in current database
double utility_val[256] = {0.0};
double max_util = 0.0;
constexpr double PRUNE_EPS = 1e-9;

// Compact alphabet & position index
int char_to_id[256];
vector<char> id_to_char;
int alpha_size = 0;
vector<vector<vector<int>>> pos_idx;

// Reusable buffers for DFOM
vector<int> last_pos;
vector<int> pat_ids;

// Top-k heap & minau results
priority_queue<TopKItem, vector<TopKItem>, WorseOnTop> topk_heap;
vector<TopKItem> minau_results;
Metrics metrics;

inline void set_char_util(char c, double v, bool case_insensitive) {
    utility_val[(unsigned char)c] = v;
    if (case_insensitive) {
        utility_val[(unsigned char)tolower((unsigned char)c)] = v;
        utility_val[(unsigned char)toupper((unsigned char)c)] = v;
    }
}

bool parse_kv_pairs(const string &text, bool case_insensitive) {
    string norm = text;
    for (char &ch : norm) {
        if (ch == ',' || ch == ';') ch = '\n';
    }
    stringstream ss(norm);
    string line;
    int loaded = 0;
    while (getline(ss, line)) {
        size_t p1 = line.find_first_not_of(" \t\r\n");
        if (p1 == string::npos || line[p1] == '#') continue;
        string tok = line.substr(p1);
        char key = tok[0];
        size_t sep = tok.find_first_of("=: \t", 1);
        if (sep == string::npos) return false;
        size_t val_pos = tok.find_first_not_of("=: \t", sep);
        if (val_pos == string::npos) return false;
        double val = stod(tok.substr(val_pos));
        if (val <= 0.0) {
            cerr << "Error: utility weight must be > 0 for '" << key << "'" << endl;
            exit(1);
        }
        set_char_util(key, val, case_insensitive);
        loaded++;
    }
    return loaded > 0;
}

void init_utility(const string &spec) {
    fill(begin(utility_val), end(utility_val), 0.0);
    if (spec == "dna") {
        // Default HANP-Miner DNA weights (Knowledge-Based Systems 2021)
        set_char_util('a', 3.0, true);
        set_char_util('g', 6.0, true);
        set_char_util('c', 6.0, true);
        set_char_util('t', 4.0, true);
        return;
    }
    if (spec == "sales" || spec == "baby") {
        // HANP-Miner Section 5.7(b) BABYSALE weights
        set_char_util('a', 1.0, true);
        set_char_util('b', 2.0, true);
        set_char_util('c', 0.3, true);
        set_char_util('d', 1.0, true);
        set_char_util('e', 5.0, true);
        set_char_util('f', 2.0, true);
        return;
    }
    if (spec == "protein") {
        // HANP-Miner protein weights (from HANP-Miner.cpp lines 197-216)
        const pair<char, double> pw[] = {
            {'a', 0.5}, {'c', 0.9}, {'d', 0.7}, {'e', 0.5}, {'f', 0.5},
            {'g', 0.7}, {'h', 0.8}, {'i', 0.5}, {'k', 0.5}, {'l', 0.5},
            {'m', 0.8}, {'n', 0.6}, {'p', 0.6}, {'q', 0.7}, {'r', 0.6},
            {'s', 0.5}, {'t', 0.5}, {'v', 0.8}, {'w', 0.8}, {'y', 0.6}
        };
        for (auto &kv : pw) set_char_util(kv.first, kv.second, true);
        return;
    }

    ifstream uf(spec);
    if (uf.is_open()) {
        stringstream buf;
        buf << uf.rdbuf();
        if (!parse_kv_pairs(buf.str(), false)) {
            cerr << "Error: failed to parse utility file: " << spec << endl;
            exit(1);
        }
        return;
    }

    if (!parse_kv_pairs(spec, false)) {
        cerr << "Error: invalid --util '" << spec
             << "' (expected dna | sales | protein | <file> | a=3,c=6,g=6,t=4)" << endl;
        exit(1);
    }
}

inline double get_tau() {
    if (use_minau_mode) return minau_threshold;
    if ((int)topk_heap.size() < top_k) return 0.0;
    return topk_heap.top().avg_util;
}

// Sound AUUB survival test: returns true iff a pattern with support upper-bound
// `supp_ub` (or exact support) can reach or generate descendants reaching `tau`.
inline bool can_reach_tau(long long supp_ub, double tau) {
    if (supp_ub <= 0) return false;
    if (use_minau_mode) {
        return ((double)supp_ub * max_util + PRUNE_EPS) >= tau;
    }
    if ((int)topk_heap.size() < top_k) return true;
    return ((double)supp_ub * max_util + PRUNE_EPS) >= tau;
}

inline void update_topk(const string &pattern, int supp, double util_sum) {
    if (supp <= 0) return;
    double au = quantize_au(supp, util_sum, (int)pattern.size());
    if (use_minau_mode) {
        if (au + PRUNE_EPS >= minau_threshold) {
            minau_results.push_back(TopKItem{pattern, supp, au});
        }
        return;
    }
    TopKItem item{pattern, supp, au};
    if ((int)topk_heap.size() < top_k) {
        topk_heap.push(move(item));
    } else if (is_better_item(item, topk_heap.top())) {
        topk_heap.pop();
        topk_heap.push(move(item));
    }
}

void read_database(const char *filename) {
    ifstream file(filename);
    if (!file.is_open()) {
        cerr << "Cannot open file: " << filename << endl;
        exit(1);
    }
    sDB.clear();
    max_seq_len = 0;
    bool present[256] = {false};

    string line;
    while (getline(file, line)) {
        while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) {
            line.pop_back();
        }
        if (line.empty()) continue;
        if ((int)line.size() > max_seq_len) max_seq_len = (int)line.size();
        for (unsigned char c : line) present[c] = true;
        sDB.push_back(move(line));
    }

    max_util = 0.0;
    for (int c = 0; c < 256; c++) {
        if (present[c]) {
            if (utility_val[c] <= 0.0) {
                cerr << "Error: character '" << (char)c << "' (ASCII " << c
                     << ") in dataset has no utility weight in '" << util_spec
                     << "'. Pass --util sales | protein | " << (char)c << "=1,..." << endl;
                exit(1);
            }
            if (utility_val[c] > max_util) max_util = utility_val[c];
        }
    }
}

void build_position_index() {
    auto t0 = Clock::now();
    memset(char_to_id, -1, sizeof(char_to_id));
    id_to_char.clear();

    bool present[256] = {false};
    for (const string &s : sDB) {
        for (unsigned char c : s) {
            present[c] = true;
        }
    }
    for (int c = 0; c < 256; c++) {
        if (present[c]) {
            char_to_id[c] = (int)id_to_char.size();
            id_to_char.push_back((char)c);
        }
    }
    alpha_size = (int)id_to_char.size();

    int nseq = (int)sDB.size();
    pos_idx.assign(nseq, vector<vector<int>>(alpha_size));
    for (int sid = 0; sid < nseq; sid++) {
        const string &s = sDB[sid];
        int len = (int)s.size();
        for (int i = 0; i < len; i++) {
            int cid = char_to_id[(unsigned char)s[i]];
            pos_idx[sid][cid].push_back(i);
        }
    }
    auto t1 = Clock::now();
    metrics.index_ms = chrono::duration<double, milli>(t1 - t0).count();
}

// ============================================================================
// Counter 1: NETGAP with LowRAM NetRange
// ============================================================================
int count_netgap_seq(const string &S, const string &pattern) {
    int m = (int)pattern.size();
    int len_S = (int)S.size();
    if (m > len_S) return 0;
    if (m == 1) {
        int cnt = 0;
        for (char c : S) {
            metrics.pos_checks++;
            if (c == pattern[0]) cnt++;
        }
        return cnt;
    }

    int ptn_len = m - 1;
    int minlen = 1;
    int maxlen = max_seq_len;

    vector<vector<NetNode>> nettree(m);
    vector<NetRange> parent_windows(ptn_len);

    for (int i = 0; i < len_S; i++) {
        metrics.pos_checks++;
        NetNode anode{i, i, i, {}, {}};

        if (pattern[0] == S[i]) {
            nettree[0].push_back(anode);
        }
        for (int j = 0; j < ptn_len; j++) {
            if (pattern[j + 1] == S[i]) {
                const auto &parents = nettree[j];
                int prev_len = (int)parents.size();
                if (prev_len == 0) break;

                NetRange &window = parent_windows[j];
                while (window.first < prev_len && i - parents[window.first].name - 1 > maxgap) {
                    window.first++;
                }
                window.past_last = max(window.past_last, window.first);
                while (window.past_last < prev_len && i - parents[window.past_last].name - 1 >= mingap) {
                    window.past_last++;
                }
                if (window.first == window.past_last) continue;

                anode.parents = window;
                nettree[j + 1].push_back(anode);
            }
        }
    }

    for (int level = 0; level < ptn_len; level++) {
        auto &parents = nettree[level];
        const auto &children = nettree[level + 1];
        int child_count = (int)children.size();
        NetRange window;
        for (int parent = 0; parent < (int)parents.size(); parent++) {
            while (window.first < child_count && children[window.first].parents.past_last <= parent) {
                window.first++;
            }
            window.past_last = max(window.past_last, window.first);
            while (window.past_last < child_count && children[window.past_last].parents.first <= parent) {
                window.past_last++;
            }
            parents[parent].children = window;
        }
    }

    for (int i = ptn_len - 1; i >= 0; i--) {
        const auto &children = nettree[i + 1];
        for (NetNode &node : nettree[i]) {
            NetRange links = node.children;
            node.used = all_of(children.begin() + links.first, children.begin() + links.past_last,
                               [](const NetNode &child) { return child.used; });
            if (node.used) {
                node.toleave = false;
            } else {
                node.min_leave = children[links.first].min_leave;
                node.max_leave = children[links.past_last - 1].max_leave;
            }
        }
    }

    int store = 0;
    vector<int> occin(m);
    for (int position = 0; position < (int)nettree[0].size(); position++) {
        if (!nettree[0][position].toleave) continue;
        int root = nettree[0][position].name;
        int a = nettree[0][position].max_leave - root + 1;
        int b = nettree[0][position].min_leave - root + 1;
        if (!((minlen <= a && a <= maxlen) || (minlen <= b && b <= maxlen))) {
            nettree[0][position].used = true;
            nettree[0][position].toleave = false;
            continue;
        }
        occin[0] = position;
        nettree[0][position].used = true;
        nettree[0][position].toleave = false;

        int j = 1;
        for (; j < m; j++) {
            int parent = occin[j - 1];
            NetRange links = nettree[j - 1][parent].children;
            int child = links.first;
            for (; child < links.past_last; child++) {
                int a1 = nettree[j][child].max_leave - root + 1;
                int b1 = nettree[j][child].min_leave - root + 1;
                if (!nettree[j][child].used &&
                    ((a1 <= maxlen && a1 >= minlen) || (b1 >= minlen && b1 <= maxlen))) {
                    occin[j] = child;
                    nettree[j][child].used = true;
                    nettree[j][child].toleave = false;
                    break;
                }
            }
            if (child == links.past_last) {
                for (int kk = 0; kk < j; kk++) {
                    int pos = occin[kk];
                    nettree[kk][pos].used = false;
                    nettree[kk][pos].toleave = true;
                }
                break;
            }
        }
        if (j == m) {
            store++;
            for (int level = ptn_len; level > 0; level--) {
                const auto &children = nettree[level];
                auto &parents = nettree[level - 1];
                int pos = occin[level];
                int num = (int)children.size();
                for (; pos < num; pos++) {
                    if (!children[pos].used) break;
                    NetRange links = children[pos].parents;
                    for (int i = links.first; i < links.past_last; i++) {
                        NetNode &parent = parents[i];
                        if (parent.used) continue;
                        NetRange siblings = parent.children;
                        if (all_of(children.begin() + siblings.first, children.begin() + siblings.past_last,
                                   [](const NetNode &child) { return child.used; })) {
                            parent.used = true;
                            parent.toleave = false;
                        }
                    }
                }
            }
        }
    }
    return store;
}

// ============================================================================
// Counter 2: Sequential DFOM
// ============================================================================
int dfom_seq_dfs(const char *S, int len_S, const char *pat, int m, int parent, int idx) {
    if (idx >= m) return 1;
    int left = parent + mingap + 1;
    int right = min(parent + maxgap + 1, len_S - 1);
    char target = pat[idx];

    for (int j = left; j <= right; j++) {
        metrics.pos_checks++;
        if (S[j] == target) {
            if (j > last_pos[idx]) {
                last_pos[idx] = j;
                if (dfom_seq_dfs(S, len_S, pat, m, j, idx + 1) == 1) {
                    return 1;
                }
            }
        }
    }
    return 0;
}

int count_dfom_seq(const string &S, const string &pattern) {
    int m = (int)pattern.size();
    int len_S = (int)S.size();
    if (m > len_S) return 0;
    if ((int)last_pos.size() < m) last_pos.resize(m);
    fill(last_pos.begin(), last_pos.begin() + m, -1);

    int occurnum = 0;
    int limit = len_S - (m - 1);
    const char *s_ptr = S.c_str();
    const char *p_ptr = pattern.c_str();
    char first_ch = p_ptr[0];

    for (int i = 0; i < limit; i++) {
        metrics.pos_checks++;
        if (s_ptr[i] != first_ch) continue;
        last_pos[0] = i;
        if (dfom_seq_dfs(s_ptr, len_S, p_ptr, m, i, 1) == 1) {
            occurnum++;
        }
    }
    return occurnum;
}

// ============================================================================
// Counter 3: Position-Indexed DFOM
// ============================================================================
int dfom_idx_dfs(int seq_id, int len_S, const int *pids, int m, int parent, int idx) {
    if (idx >= m) return 1;
    int left = parent + mingap + 1;
    int right = min(parent + maxgap + 1, len_S - 1);
    int start_val = max(left, last_pos[idx] + 1);
    if (start_val > right) return 0;

    const vector<int> &plist = pos_idx[seq_id][pids[idx]];
    auto it = lower_bound(plist.begin(), plist.end(), start_val);
    for (; it != plist.end(); ++it) {
        int j = *it;
        metrics.pos_checks++;
        if (j > right) break;
        last_pos[idx] = j;
        if (dfom_idx_dfs(seq_id, len_S, pids, m, j, idx + 1) == 1) {
            return 1;
        }
    }
    return 0;
}

int count_dfom_indexed(int seq_id, const int *pids, int m) {
    int len_S = (int)sDB[seq_id].size();
    if (m > len_S) return 0;
    if (m == 1) return (int)pos_idx[seq_id][pids[0]].size();

    if ((int)last_pos.size() < m) last_pos.resize(m);
    fill(last_pos.begin(), last_pos.begin() + m, -1);

    int occurnum = 0;
    int limit = len_S - (m - 1);
    const vector<int> &rlist = pos_idx[seq_id][pids[0]];
    for (int i : rlist) {
        metrics.pos_checks++;
        if (i >= limit) break;
        last_pos[0] = i;
        if (dfom_idx_dfs(seq_id, len_S, pids, m, i, 1) == 1) {
            occurnum++;
        }
    }
    return occurnum;
}

// ============================================================================
// AUUB-QMSP Filtering & Prefix-Suffix Join Candidate Generation
// ============================================================================
void qmsp_auub_filter(vector<LevelPattern> &level_pats) {
    double tau = get_tau();
    size_t write_idx = 0;
    for (size_t i = 0; i < level_pats.size(); i++) {
        if (can_reach_tau(level_pats[i].total_supp, tau)) {
            if (write_idx != i) level_pats[write_idx] = move(level_pats[i]);
            write_idx++;
        }
    }
    level_pats.resize(write_idx);
}

int binary_search_prefix(const vector<LevelPattern> &prev, int prefix_len, const string &key) {
    int low = 0, high = (int)prev.size() - 1;
    int ans = -1;
    while (low <= high) {
        int mid = low + (high - low) / 2;
        int cmp = prev[mid].pattern.compare(0, prefix_len, key, 0, prefix_len);
        if (cmp == 0) {
            ans = mid;
            high = mid - 1;
        } else if (cmp < 0) {
            low = mid + 1;
        } else {
            high = mid - 1;
        }
    }
    return ans;
}

void gen_candidates(const vector<LevelPattern> &prev, int level, vector<Candidate> &cands) {
    cands.clear();
    int size = (int)prev.size();
    if (size == 0) return;

    int sub_len = level - 1;
    if (sub_len == 0) {
        cands.reserve((size_t)size * size);
        for (int i = 0; i < size; i++) {
            for (int j = 0; j < size; j++) {
                string cand = prev[i].pattern;
                cand.push_back(prev[j].pattern[0]);
                cands.push_back({move(cand), i, j});
            }
        }
        return;
    }

    int start = 0;
    for (int i = 0; i < size; i++) {
        string R = prev[i].pattern.substr(1, sub_len);
        if (start < 0 || start >= size || prev[start].pattern.compare(0, sub_len, R, 0, sub_len) != 0) {
            start = binary_search_prefix(prev, sub_len, R);
        }
        if (start < 0) {
            start = 0;
            continue;
        }
        int cur = start;
        while (cur < size && prev[cur].pattern.compare(0, sub_len, R, 0, sub_len) == 0) {
            string cand = prev[i].pattern;
            cand.push_back(prev[cur].pattern[level - 1]);
            cands.push_back({move(cand), i, cur});
            cur++;
        }
    }
}

// ============================================================================
// Level 1 Initialization
// ============================================================================
void init_level1(vector<LevelPattern> &curr_level) {
    curr_level.clear();
    bool use_index = (run_mode == RunMode::DFOM_IDX || run_mode == RunMode::DFOM_BOUND || run_mode == RunMode::DFOM_FULL);
    bool keep_seq_lists = (run_mode == RunMode::DFOM_BOUND || run_mode == RunMode::DFOM_FULL);

    if (use_index) {
        int nseq = (int)sDB.size();
        for (int cid = 0; cid < alpha_size; cid++) {
            char ch = id_to_char[cid];
            LevelPattern lp;
            lp.pattern.assign(1, ch);
            lp.total_supp = 0;
            lp.util_sum = utility_val[(unsigned char)ch];
            for (int sid = 0; sid < nseq; sid++) {
                int c = (int)pos_idx[sid][cid].size();
                if (c > 0) {
                    lp.total_supp += c;
                    if (keep_seq_lists) lp.seq_supps.append(sid, c);
                }
            }
            if (lp.total_supp > 0) {
                update_topk(lp.pattern, lp.total_supp, lp.util_sum);
                curr_level.push_back(move(lp));
            }
        }
    } else {
        int counter[256] = {0};
        for (const string &s : sDB) {
            for (unsigned char c : s) {
                counter[c]++;
            }
        }
        for (int c = 0; c < 256; c++) {
            if (counter[c] > 0) {
                LevelPattern lp;
                lp.pattern.assign(1, (char)c);
                lp.total_supp = counter[c];
                lp.util_sum = utility_val[c];
                update_topk(lp.pattern, lp.total_supp, lp.util_sum);
                curr_level.push_back(move(lp));
            }
        }
    }
}

// ============================================================================
// Main Top-K High Average-Utility Mining Loop
// ============================================================================
void mine_topk_hanp() {
    bool use_index = (run_mode == RunMode::DFOM_IDX || run_mode == RunMode::DFOM_BOUND || run_mode == RunMode::DFOM_FULL);
    bool use_bounds = (run_mode == RunMode::DFOM_BOUND || run_mode == RunMode::DFOM_FULL);
    bool use_early_stop = (run_mode == RunMode::DFOM_FULL);

    if (use_index) {
        build_position_index();
    }

    vector<LevelPattern> curr_level;
    vector<LevelPattern> next_level;
    vector<Candidate> candidates;
    SeqSupports inter;
    SeqSupports cur_seq_supps;

    init_level1(curr_level);

    int level = 1;
    int nseq = (int)sDB.size();

    while (!curr_level.empty()) {
        qmsp_auub_filter(curr_level);
        if (curr_level.empty()) break;

        gen_candidates(curr_level, level, candidates);
        if (candidates.empty()) break;

        metrics.candidates_generated += (long long)candidates.size();
        next_level.clear();

        int pat_len = level + 1;
        if ((int)pat_ids.size() < pat_len) pat_ids.resize(pat_len);

        for (const Candidate &cand : candidates) {
            double tau = get_tau();
            const LevelPattern &A = curr_level[cand.idxA];
            const LevelPattern &B = curr_level[cand.idxB];
            double cand_util_sum = A.util_sum + utility_val[(unsigned char)cand.pattern.back()];

            if (use_bounds) {
                // Global AUUB check before intersecting per-sequence lists
                int u_global = min(A.total_supp, B.total_supp);
                if (!can_reach_tau(u_global, tau)) {
                    metrics.pruned_global++;
                    continue;
                }

                // Per-sequence tight AUUB via two-pointer intersection
                auto ti0 = Clock::now();
                inter.clear();
                int u_seq = 0;
                auto left = A.seq_supps.reader();
                auto right = B.seq_supps.reader();
                SeqSupp a, b;
                bool has_a = left.next(a);
                bool has_b = right.next(b);
                while (has_a && has_b) {
                    if (a.seq_id == b.seq_id) {
                        int m = min(a.supp, b.supp);
                        inter.append(a.seq_id, m);
                        u_seq += m;
                        has_a = left.next(a);
                        has_b = right.next(b);
                    } else if (a.seq_id < b.seq_id) {
                        has_a = left.next(a);
                    } else {
                        has_b = right.next(b);
                    }
                }
                auto ti1 = Clock::now();
                metrics.intersect_ms += chrono::duration<double, milli>(ti1 - ti0).count();

                if (!can_reach_tau(u_seq, tau)) {
                    metrics.pruned_seq++;
                    continue;
                }

                for (int c = 0; c < pat_len; c++) {
                    pat_ids[c] = char_to_id[(unsigned char)cand.pattern[c]];
                }

                int acc_supp = 0;
                int rem_ub = u_seq;
                bool stopped = false;
                cur_seq_supps.clear();

                auto common = inter.reader();
                SeqSupp entry;
                while (common.next(entry)) {
                    metrics.seq_counter_calls++;
                    int s = count_dfom_indexed(entry.seq_id, pat_ids.data(), pat_len);
                    if (s > 0) {
                        acc_supp += s;
                        cur_seq_supps.append(entry.seq_id, s);
                    }
                    rem_ub -= entry.supp;
                    if (use_early_stop && common.has_next() && !can_reach_tau(acc_supp + rem_ub, tau)) {
                        metrics.early_stops++;
                        stopped = true;
                        break;
                    }
                }

                if (!stopped && acc_supp > 0) {
                    update_topk(cand.pattern, acc_supp, cand_util_sum);
                    if (can_reach_tau(acc_supp, get_tau())) {
                        LevelPattern lp;
                        lp.pattern = cand.pattern;
                        lp.total_supp = acc_supp;
                        lp.util_sum = cand_util_sum;
                        lp.seq_supps = cur_seq_supps;
                        next_level.push_back(move(lp));
                    }
                }
            } else {
                int occnum = 0;
                if (run_mode == RunMode::DFOM_IDX) {
                    for (int c = 0; c < pat_len; c++) {
                        pat_ids[c] = char_to_id[(unsigned char)cand.pattern[c]];
                    }
                    for (int sid = 0; sid < nseq; sid++) {
                        if ((int)sDB[sid].size() >= pat_len) {
                            metrics.seq_counter_calls++;
                            occnum += count_dfom_indexed(sid, pat_ids.data(), pat_len);
                        }
                    }
                } else if (run_mode == RunMode::DFOM_SEQ) {
                    for (int sid = 0; sid < nseq; sid++) {
                        if ((int)sDB[sid].size() >= pat_len) {
                            metrics.seq_counter_calls++;
                            occnum += count_dfom_seq(sDB[sid], cand.pattern);
                        }
                    }
                } else {
                    for (int sid = 0; sid < nseq; sid++) {
                        if ((int)sDB[sid].size() >= pat_len) {
                            metrics.seq_counter_calls++;
                            occnum += count_netgap_seq(sDB[sid], cand.pattern);
                        }
                    }
                }

                if (occnum > 0) {
                    update_topk(cand.pattern, occnum, cand_util_sum);
                    if (can_reach_tau(occnum, get_tau())) {
                        LevelPattern lp;
                        lp.pattern = cand.pattern;
                        lp.total_supp = occnum;
                        lp.util_sum = cand_util_sum;
                        next_level.push_back(move(lp));
                    }
                }
            }
        }

        curr_level.swap(next_level);
        next_level.clear();
        level++;
    }
}

RunMode parse_mode(const string &m) {
    if (m == "netgap") return RunMode::NETGAP;
    if (m == "dfom_seq") return RunMode::DFOM_SEQ;
    if (m == "dfom_idx") return RunMode::DFOM_IDX;
    if (m == "dfom_bound") return RunMode::DFOM_BOUND;
    if (m == "dfom_full") return RunMode::DFOM_FULL;
    cerr << "Unknown mode: " << m << " (expected netgap|dfom_seq|dfom_idx|dfom_bound|dfom_full)" << endl;
    exit(1);
}

const char *mode_name(RunMode m) {
    switch (m) {
        case RunMode::NETGAP: return "netgap";
        case RunMode::DFOM_SEQ: return "dfom_seq";
        case RunMode::DFOM_IDX: return "dfom_idx";
        case RunMode::DFOM_BOUND: return "dfom_bound";
        case RunMode::DFOM_FULL: return "dfom_full";
    }
    return "unknown";
}

double get_peak_ram_mb() {
    PROCESS_MEMORY_COUNTERS pmc;
    if (GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof(pmc))) {
        return (double)pmc.PeakWorkingSetSize / (1024.0 * 1024.0);
    }
    return 0.0;
}

string json_escape(const string &s) {
    string out;
    out.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else {
                    out.push_back((char)c);
                }
        }
    }
    return out;
}

struct TraceOccurrence {
    int occ_index;
    vector<int> positions;
    vector<int> node_indices;
    vector<char> symbols;
    vector<int> gaps;
};

void run_trace_mode(const char *filename) {
    int nseq = (int)sDB.size();
    if (nseq == 0) {
        cerr << "Error: empty dataset" << endl;
        exit(1);
    }

    // Compute per-sequence NETGAP support breakdown
    vector<pair<int, int>> seq_supports;
    long long total_support = 0;
    int auto_seq = -1;
    for (int sid = 0; sid < nseq; sid++) {
        int s = count_netgap_seq(sDB[sid], trace_pattern);
        total_support += s;
        if (s > 0 && auto_seq < 0) auto_seq = sid;
        if (nseq <= 50 || s > 0) {
            seq_supports.push_back({sid, s});
        }
    }

    int target_seq = trace_seq;
    if (target_seq < 0) {
        target_seq = (auto_seq >= 0) ? auto_seq : 0;
    }
    if (target_seq >= nseq) {
        cerr << "Error: --seq " << target_seq << " out of range [0, " << (nseq - 1) << "]" << endl;
        exit(1);
    }

    const string &S = sDB[target_seq];
    int m = (int)trace_pattern.size();
    int len_S = (int)S.size();
    int ptn_len = m - 1;
    int minlen = 1;
    int maxlen = max_seq_len;

    vector<vector<NetNode>> nettree(m);
    vector<vector<int>> node_occ_id(m);
    vector<TraceOccurrence> occurrences;
    int support = 0;

    if (m == 1) {
        for (int i = 0; i < len_S; i++) {
            if (S[i] == trace_pattern[0]) {
                int idx = (int)nettree[0].size();
                NetNode anode{i, i, i, {}, {}, true, false};
                nettree[0].push_back(anode);
                node_occ_id[0].push_back(support);
                TraceOccurrence occ;
                occ.occ_index = support;
                occ.positions.push_back(i);
                occ.node_indices.push_back(idx);
                occ.symbols.push_back(S[i]);
                occurrences.push_back(move(occ));
                support++;
            }
        }
    } else if (m <= len_S) {
        vector<NetRange> parent_windows(ptn_len);
        for (int i = 0; i < len_S; i++) {
            NetNode anode{i, i, i, {}, {}};
            if (trace_pattern[0] == S[i]) {
                nettree[0].push_back(anode);
            }
            for (int j = 0; j < ptn_len; j++) {
                if (trace_pattern[j + 1] == S[i]) {
                    const auto &parents = nettree[j];
                    int prev_len = (int)parents.size();
                    if (prev_len == 0) break;

                    NetRange &window = parent_windows[j];
                    while (window.first < prev_len && i - parents[window.first].name - 1 > maxgap) {
                        window.first++;
                    }
                    window.past_last = max(window.past_last, window.first);
                    while (window.past_last < prev_len && i - parents[window.past_last].name - 1 >= mingap) {
                        window.past_last++;
                    }
                    if (window.first == window.past_last) continue;

                    anode.parents = window;
                    nettree[j + 1].push_back(anode);
                }
            }
        }

        for (int level = 0; level < ptn_len; level++) {
            auto &parents = nettree[level];
            const auto &children = nettree[level + 1];
            int child_count = (int)children.size();
            NetRange window;
            for (int parent = 0; parent < (int)parents.size(); parent++) {
                while (window.first < child_count && children[window.first].parents.past_last <= parent) {
                    window.first++;
                }
                window.past_last = max(window.past_last, window.first);
                while (window.past_last < child_count && children[window.past_last].parents.first <= parent) {
                    window.past_last++;
                }
                parents[parent].children = window;
            }
        }

        for (int i = ptn_len - 1; i >= 0; i--) {
            const auto &children = nettree[i + 1];
            for (NetNode &node : nettree[i]) {
                NetRange links = node.children;
                node.used = all_of(children.begin() + links.first, children.begin() + links.past_last,
                                   [](const NetNode &child) { return child.used; });
                if (node.used) {
                    node.toleave = false;
                } else {
                    node.min_leave = children[links.first].min_leave;
                    node.max_leave = children[links.past_last - 1].max_leave;
                }
            }
        }

        for (int lv = 0; lv < m; lv++) {
            node_occ_id[lv].assign(nettree[lv].size(), -1);
        }

        vector<int> occin(m);
        for (int position = 0; position < (int)nettree[0].size(); position++) {
            if (!nettree[0][position].toleave) continue;
            int root = nettree[0][position].name;
            int a = nettree[0][position].max_leave - root + 1;
            int b = nettree[0][position].min_leave - root + 1;
            if (!((minlen <= a && a <= maxlen) || (minlen <= b && b <= maxlen))) {
                nettree[0][position].used = true;
                nettree[0][position].toleave = false;
                continue;
            }
            occin[0] = position;
            nettree[0][position].used = true;
            nettree[0][position].toleave = false;

            int j = 1;
            for (; j < m; j++) {
                int parent = occin[j - 1];
                NetRange links = nettree[j - 1][parent].children;
                int child = links.first;
                for (; child < links.past_last; child++) {
                    int a1 = nettree[j][child].max_leave - root + 1;
                    int b1 = nettree[j][child].min_leave - root + 1;
                    if (!nettree[j][child].used &&
                        ((a1 <= maxlen && a1 >= minlen) || (b1 >= minlen && b1 <= maxlen))) {
                        occin[j] = child;
                        nettree[j][child].used = true;
                        nettree[j][child].toleave = false;
                        break;
                    }
                }
                if (child == links.past_last) {
                    for (int kk = 0; kk < j; kk++) {
                        int pos = occin[kk];
                        nettree[kk][pos].used = false;
                        nettree[kk][pos].toleave = true;
                    }
                    break;
                }
            }
            if (j == m) {
                TraceOccurrence occ;
                occ.occ_index = support;
                for (int lv = 0; lv < m; lv++) {
                    int idx = occin[lv];
                    int seq_pos = nettree[lv][idx].name;
                    node_occ_id[lv][idx] = support;
                    occ.positions.push_back(seq_pos);
                    occ.node_indices.push_back(idx);
                    occ.symbols.push_back(S[seq_pos]);
                    if (lv > 0) {
                        occ.gaps.push_back(seq_pos - occ.positions[lv - 1] - 1);
                    }
                }
                occurrences.push_back(move(occ));
                support++;

                for (int level = ptn_len; level > 0; level--) {
                    const auto &children = nettree[level];
                    auto &parents = nettree[level - 1];
                    int pos = occin[level];
                    int num = (int)children.size();
                    for (; pos < num; pos++) {
                        if (!children[pos].used) break;
                        NetRange links = children[pos].parents;
                        for (int i = links.first; i < links.past_last; i++) {
                            NetNode &parent = parents[i];
                            if (parent.used) continue;
                            NetRange siblings = parent.children;
                            if (all_of(children.begin() + siblings.first, children.begin() + siblings.past_last,
                                       [](const NetNode &child) { return child.used; })) {
                                parent.used = true;
                                parent.toleave = false;
                            }
                        }
                    }
                }
            }
        }
    }

    // Count total nodes & edges, and select subset up to trace_max_nodes
    struct NodeRef {
        int level;
        int idx;
        int pos;
    };
    vector<NodeRef> all_nodes;
    long long total_edges = 0;
    for (int lv = 0; lv < m; lv++) {
        for (int idx = 0; idx < (int)nettree[lv].size(); idx++) {
            all_nodes.push_back({lv, idx, nettree[lv][idx].name});
            if (lv < ptn_len) {
                const NetRange &ch = nettree[lv][idx].children;
                total_edges += max(0, ch.past_last - ch.first);
            }
        }
    }

    int total_nodes = (int)all_nodes.size();
    bool truncated = (trace_max_nodes > 0 && total_nodes > trace_max_nodes);
    vector<vector<bool>> keep_node(m);
    for (int lv = 0; lv < m; lv++) {
        keep_node[lv].assign(nettree[lv].size(), !truncated);
    }

    if (truncated) {
        int kept_count = 0;
        bool has_focus_occ = (trace_focus_occ >= 0 && trace_focus_occ < (int)occurrences.size());
        if (has_focus_occ) {
            const auto &focc = occurrences[trace_focus_occ];
            for (int lv = 0; lv < (int)focc.node_indices.size(); lv++) {
                int idx = focc.node_indices[lv];
                if (!keep_node[lv][idx] && kept_count < trace_max_nodes) {
                    keep_node[lv][idx] = true;
                    kept_count++;
                }
            }
            const vector<int> &fpositions = focc.positions;
            auto min_dist_to_occ = [&fpositions](int pos) {
                int best = INT_MAX;
                for (int fp : fpositions) {
                    int d = abs(pos - fp);
                    if (d < best) best = d;
                }
                return best;
            };
            sort(all_nodes.begin(), all_nodes.end(), [&](const NodeRef &a, const NodeRef &b) {
                int da = min_dist_to_occ(a.pos);
                int db = min_dist_to_occ(b.pos);
                if (da != db) return da < db;
                if (a.pos != b.pos) return a.pos < b.pos;
                if (a.level != b.level) return a.level < b.level;
                return a.idx < b.idx;
            });
        } else if (trace_focus_pos >= 0) {
            sort(all_nodes.begin(), all_nodes.end(), [](const NodeRef &a, const NodeRef &b) {
                int da = abs(a.pos - trace_focus_pos);
                int db = abs(b.pos - trace_focus_pos);
                if (da != db) return da < db;
                if (a.pos != b.pos) return a.pos < b.pos;
                if (a.level != b.level) return a.level < b.level;
                return a.idx < b.idx;
            });
        } else {
            sort(all_nodes.begin(), all_nodes.end(), [](const NodeRef &a, const NodeRef &b) {
                if (a.pos != b.pos) return a.pos < b.pos;
                if (a.level != b.level) return a.level < b.level;
                return a.idx < b.idx;
            });
        }
        int limit = min(trace_max_nodes, total_nodes);
        for (const auto &nr : all_nodes) {
            if (kept_count >= limit) break;
            if (!keep_node[nr.level][nr.idx]) {
                keep_node[nr.level][nr.idx] = true;
                kept_count++;
            }
        }
    }

    int shown_nodes = 0;
    for (int lv = 0; lv < m; lv++) {
        for (bool k : keep_node[lv]) {
            if (k) shown_nodes++;
        }
    }

    struct EdgeOut {
        int src_lv, src_idx;
        int dst_lv, dst_idx;
        int gap;
        bool is_counted;
        int occ_index;
    };
    vector<EdgeOut> shown_edges;
    for (int lv = 0; lv < ptn_len; lv++) {
        for (int idx = 0; idx < (int)nettree[lv].size(); idx++) {
            if (!keep_node[lv][idx]) continue;
            const NetRange &ch = nettree[lv][idx].children;
            int src_occ = node_occ_id[lv][idx];
            for (int c = ch.first; c < ch.past_last; c++) {
                if (!keep_node[lv + 1][c]) continue;
                int dst_occ = node_occ_id[lv + 1][c];
                bool is_counted = (src_occ >= 0 && src_occ == dst_occ);
                int gap = nettree[lv + 1][c].name - nettree[lv][idx].name - 1;
                shown_edges.push_back({lv, idx, lv + 1, c, gap, is_counted, is_counted ? src_occ : -1});
            }
        }
    }

    cout << "{\n";
    cout << "  \"config\": {\n";
    cout << "    \"file\": \"" << json_escape(filename) << "\",\n";
    cout << "    \"motif\": \"" << json_escape(trace_pattern) << "\",\n";
    cout << "    \"mingap\": " << mingap << ",\n";
    cout << "    \"maxgap\": " << maxgap << ",\n";
    cout << "    \"seq_index\": " << target_seq << ",\n";
    cout << "    \"max_nodes\": " << trace_max_nodes << ",\n";
    cout << "    \"focus_pos\": " << trace_focus_pos << ",\n";
    cout << "    \"focus_occ\": " << trace_focus_occ << "\n";
    cout << "  },\n";
    cout << "  \"seq_index\": " << target_seq << ",\n";
    cout << "  \"sequence_length\": " << len_S << ",\n";
    cout << "  \"num_sequences\": " << nseq << ",\n";
    cout << "  \"support\": " << support << ",\n";
    cout << "  \"total_support\": " << total_support << ",\n";
    cout << "  \"total_nodes\": " << total_nodes << ",\n";
    cout << "  \"total_edges\": " << total_edges << ",\n";
    cout << "  \"shown_nodes\": " << shown_nodes << ",\n";
    cout << "  \"shown_edges\": " << shown_edges.size() << ",\n";
    cout << "  \"truncated\": " << (truncated ? "true" : "false") << ",\n";

    // sequence_supports (capped at 500 entries)
    cout << "  \"sequence_supports\": [";
    size_t ss_cap = min((size_t)500, seq_supports.size());
    for (size_t i = 0; i < ss_cap; i++) {
        int sid = seq_supports[i].first;
        if (i > 0) cout << ", ";
        cout << "{\"seq_index\": " << sid
             << ", \"length\": " << sDB[sid].size()
             << ", \"support\": " << seq_supports[i].second << "}";
    }
    cout << "],\n";

    // nodes
    cout << "  \"nodes\": [\n";
    bool first_node = true;
    for (int lv = 0; lv < m; lv++) {
        for (int idx = 0; idx < (int)nettree[lv].size(); idx++) {
            if (!keep_node[lv][idx]) continue;
            const NetNode &nd = nettree[lv][idx];
            int occ_id = node_occ_id[lv][idx];
            if (!first_node) cout << ",\n";
            first_node = false;
            string nid = "L" + to_string(lv) + "_" + to_string(idx);
            string ch(1, S[nd.name]);
            cout << "    {\"id\": \"" << nid << "\", \"level\": " << lv
                 << ", \"index\": " << idx << ", \"pos\": " << nd.name
                 << ", \"char\": \"" << json_escape(ch) << "\", \"used\": " << (nd.used ? "true" : "false")
                 << ", \"is_counted\": " << (occ_id >= 0 ? "true" : "false")
                 << ", \"occ_index\": " << occ_id << "}";
        }
    }
    cout << "\n  ],\n";

    // edges
    cout << "  \"edges\": [\n";
    for (size_t i = 0; i < shown_edges.size(); i++) {
        const auto &e = shown_edges[i];
        string src_id = "L" + to_string(e.src_lv) + "_" + to_string(e.src_idx);
        string dst_id = "L" + to_string(e.dst_lv) + "_" + to_string(e.dst_idx);
        if (i > 0) cout << ",\n";
        cout << "    {\"source\": \"" << src_id << "\", \"target\": \"" << dst_id
             << "\", \"gap\": " << e.gap
             << ", \"is_counted\": " << (e.is_counted ? "true" : "false")
             << ", \"occ_index\": " << e.occ_index << "}";
    }
    cout << "\n  ],\n";

    // occurrences: include first trace_max_occ + any occurrence referenced by kept nodes + window around focus_occ
    vector<bool> include_occ(occurrences.size(), false);
    size_t occ_cap = min((size_t)trace_max_occ, occurrences.size());
    for (size_t i = 0; i < occ_cap; i++) {
        include_occ[i] = true;
    }
    if (trace_focus_occ >= 0 && trace_focus_occ < (int)occurrences.size()) {
        int lo = max(0, trace_focus_occ - 50);
        int hi = min((int)occurrences.size(), trace_focus_occ + 51);
        for (int i = lo; i < hi; i++) include_occ[i] = true;
    }
    for (int lv = 0; lv < m; lv++) {
        for (int idx = 0; idx < (int)nettree[lv].size(); idx++) {
            if (!keep_node[lv][idx]) continue;
            int oid = node_occ_id[lv][idx];
            if (oid >= 0 && oid < (int)occurrences.size()) {
                include_occ[oid] = true;
            }
        }
    }

    cout << "  \"total_occurrences\": " << occurrences.size() << ",\n";
    cout << "  \"occurrences\": [\n";
    bool first_occ = true;
    for (size_t i = 0; i < occurrences.size(); i++) {
        if (!include_occ[i]) continue;
        const auto &occ = occurrences[i];
        if (!first_occ) cout << ",\n";
        first_occ = false;
        cout << "    {\"occ_index\": " << occ.occ_index << ", \"positions\": [";
        for (size_t j = 0; j < occ.positions.size(); j++) {
            if (j > 0) cout << ", ";
            cout << occ.positions[j];
        }
        cout << "], \"node_ids\": [";
        for (size_t j = 0; j < occ.node_indices.size(); j++) {
            if (j > 0) cout << ", ";
            cout << "\"L" << j << "_" << occ.node_indices[j] << "\"";
        }
        cout << "], \"symbols\": [";
        for (size_t j = 0; j < occ.symbols.size(); j++) {
            if (j > 0) cout << ", ";
            string sym(1, occ.symbols[j]);
            cout << "\"" << json_escape(sym) << "\"";
        }
        cout << "], \"gaps\": [";
        for (size_t j = 0; j < occ.gaps.size(); j++) {
            if (j > 0) cout << ", ";
            cout << occ.gaps[j];
        }
        cout << "]}";
    }
    cout << "\n  ]\n";
    cout << "}" << endl;
}

int main(int argc, const char *argv[]) {
    if (argc < 5) {
        cout << "Usage: " << argv[0]
             << " <file> <mingap> <maxgap> <k> [mode] [--util <dna|sales|protein|file|a=3,...>] [--quiet] [--json] [--trace <pattern> --seq <idx> --max-nodes <n> --focus-pos <pos>]" << endl;
        cout << "Modes: netgap | dfom_seq | dfom_idx | dfom_bound | dfom_full (default)" << endl;
        return 1;
    }

    const char *filename = argv[1];
    mingap = atoi(argv[2]);
    maxgap = atoi(argv[3]);
    top_k = atoi(argv[4]);

    for (int i = 5; i < argc; i++) {
        string arg = argv[i];
        if (arg == "--quiet" || arg == "-q") {
            quiet_mode = true;
        } else if (arg == "--json") {
            json_mode = true;
        } else if (arg == "--util" || arg == "-u") {
            if (i + 1 >= argc) {
                cerr << "Error: --util requires an argument" << endl;
                return 1;
            }
            util_spec = argv[++i];
        } else if (arg == "--trace") {
            if (i + 1 >= argc) {
                cerr << "Error: --trace requires a pattern" << endl;
                return 1;
            }
            trace_pattern = argv[++i];
        } else if (arg == "--seq") {
            if (i + 1 >= argc) {
                cerr << "Error: --seq requires an integer" << endl;
                return 1;
            }
            trace_seq = atoi(argv[++i]);
        } else if (arg == "--max-nodes") {
            if (i + 1 >= argc) {
                cerr << "Error: --max-nodes requires an integer" << endl;
                return 1;
            }
            trace_max_nodes = atoi(argv[++i]);
        } else if (arg == "--focus-pos") {
            if (i + 1 >= argc) {
                cerr << "Error: --focus-pos requires an integer" << endl;
                return 1;
            }
            trace_focus_pos = atoi(argv[++i]);
        } else if (arg == "--focus-occ") {
            if (i + 1 >= argc) {
                cerr << "Error: --focus-occ requires an integer" << endl;
                return 1;
            }
            trace_focus_occ = atoi(argv[++i]);
        } else if (arg == "--minau") {
            if (i + 1 >= argc) {
                cerr << "Error: --minau requires a number" << endl;
                return 1;
            }
            use_minau_mode = true;
            minau_threshold = stod(argv[++i]);
        } else {
            run_mode = parse_mode(arg);
        }
    }

    if (trace_pattern.empty() && !use_minau_mode && top_k <= 0) {
        cerr << "Error: k must be > 0" << endl;
        return 1;
    }
    if (use_minau_mode && minau_threshold <= 0.0) {
        cerr << "Error: minau must be > 0" << endl;
        return 1;
    }

    init_utility(util_spec);

    auto t_start = Clock::now();
    read_database(filename);
    auto t_read = Clock::now();
    metrics.read_ms = chrono::duration<double, milli>(t_read - t_start).count();

    if (!trace_pattern.empty()) {
        run_trace_mode(filename);
        return 0;
    }

    mine_topk_hanp();

    double final_tau = get_tau();
    vector<TopKItem> results;
    if (use_minau_mode) {
        results = move(minau_results);
    } else {
        while (!topk_heap.empty()) {
            results.push_back(topk_heap.top());
            topk_heap.pop();
        }
    }
    sort(results.begin(), results.end(), [](const TopKItem &a, const TopKItem &b) {
        return is_better_item(a, b);
    });

    auto t_end = Clock::now();
    metrics.total_ms = chrono::duration<double, milli>(t_end - t_start).count();
    metrics.peak_ram_mb = get_peak_ram_mb();

    if (json_mode) {
        cout << "{\n";
        cout << "  \"config\": {\n";
        cout << "    \"file\": \"" << json_escape(filename) << "\",\n";
        cout << "    \"mingap\": " << mingap << ",\n";
        cout << "    \"maxgap\": " << maxgap << ",\n";
        cout << "    \"threshold_mode\": \"" << (use_minau_mode ? "minau" : "topk") << "\",\n";
        if (use_minau_mode) {
            cout << fixed << setprecision(6);
            cout << "    \"minau\": " << minau_threshold << ",\n";
            cout << "    \"k\": null,\n";
        } else {
            cout << "    \"minau\": null,\n";
            cout << "    \"k\": " << top_k << ",\n";
        }
        cout << "    \"mode\": \"" << mode_name(run_mode) << "\",\n";
        cout << "    \"util\": \"" << json_escape(util_spec) << "\",\n";
        cout << fixed << setprecision(6);
        cout << "    \"max_util\": " << max_util << ",\n";
        cout << "    \"num_sequences\": " << sDB.size() << ",\n";
        cout << "    \"max_seq_len\": " << max_seq_len << "\n";
        cout << "  },\n";
        cout << "  \"summary\": {\n";
        cout << "    \"mode\": \"" << mode_name(run_mode) << "\",\n";
        cout << "    \"util\": \"" << json_escape(util_spec) << "\",\n";
        cout << fixed << setprecision(9);
        cout << "    \"tau\": " << final_tau << ",\n";
        cout << fixed << setprecision(3);
        cout << "    \"total_ms\": " << metrics.total_ms << ",\n";
        cout << "    \"read_ms\": " << metrics.read_ms << ",\n";
        cout << "    \"index_ms\": " << metrics.index_ms << ",\n";
        cout << "    \"intersect_ms\": " << metrics.intersect_ms << ",\n";
        cout << "    \"peak_ram_mb\": " << metrics.peak_ram_mb << ",\n";
        cout << "    \"cands\": " << metrics.candidates_generated << ",\n";
        cout << "    \"pruned_global\": " << metrics.pruned_global << ",\n";
        cout << "    \"pruned_seq\": " << metrics.pruned_seq << ",\n";
        cout << "    \"early_stops\": " << metrics.early_stops << ",\n";
        cout << "    \"seq_calls\": " << metrics.seq_counter_calls << ",\n";
        cout << "    \"pos_checks\": " << metrics.pos_checks << ",\n";
        cout << "    \"returned\": " << results.size() << "\n";
        cout << "  },\n";
        cout << "  \"patterns\": [\n";
        for (size_t i = 0; i < results.size(); i++) {
            if (i > 0) cout << ",\n";
            cout << "    {\"rank\": " << (i + 1)
                 << ", \"motif\": \"" << json_escape(results[i].pattern) << "\"";
            cout << fixed << setprecision(9);
            cout << ", \"au\": " << results[i].avg_util;
            cout << fixed << setprecision(3);
            cout << ", \"au_display\": " << results[i].avg_util
                 << ", \"support\": " << results[i].support
                 << ", \"length\": " << results[i].pattern.size() << "}";
        }
        cout << "\n  ]\n";
        cout << "}" << endl;
        return 0;
    }

    if (!quiet_mode) {
        cout << fixed << setprecision(3);
        cout << "Top-" << top_k << " High Average-Utility patterns (" << results.size()
             << " found, util=" << util_spec << ", max_util=" << max_util
             << ", tau=" << final_tau << "):" << endl;
        for (size_t i = 0; i < results.size(); i++) {
            cout << (i + 1) << "\t" << results[i].pattern
                 << "\t" << results[i].avg_util
                 << "\t" << results[i].support
                 << "\t" << results[i].pattern.size() << "\n";
        }
    }

    cout << fixed << setprecision(3);
    cout << "SUMMARY"
         << "\tmode=" << mode_name(run_mode)
         << "\tutil=" << util_spec
         << "\ttau=" << final_tau
         << "\ttotal_ms=" << metrics.total_ms
         << "\tread_ms=" << metrics.read_ms
         << "\tindex_ms=" << metrics.index_ms
         << "\tintersect_ms=" << metrics.intersect_ms
         << "\tpeak_ram_mb=" << metrics.peak_ram_mb
         << "\tcands=" << metrics.candidates_generated
         << "\tpruned_global=" << metrics.pruned_global
         << "\tpruned_seq=" << metrics.pruned_seq
         << "\tearly_stops=" << metrics.early_stops
         << "\tseq_calls=" << metrics.seq_counter_calls
         << "\tpos_checks=" << metrics.pos_checks
         << "\treturned=" << results.size()
         << endl;

    return 0;
}
