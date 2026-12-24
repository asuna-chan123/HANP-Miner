#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <queue>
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
        // IDs are appended in ascending order. Nearby IDs and small support
        // values typically use one byte each.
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
};

// Min-heap comparator: worst item (lowest support; on tie, lexicographically largest pattern) on top.
struct WorseOnTop {
    bool operator()(const TopKItem &a, const TopKItem &b) const {
        if (a.support != b.support) return a.support > b.support;
        return a.pattern < b.pattern;
    }
};

// Adjacent Nettree levels are ordered by sequence position. Each node's
// gap-compatible neighbours occupy one contiguous range in the other level.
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

// Compact alphabet & position index
int char_to_id[256];
vector<char> id_to_char;
int alpha_size = 0;
vector<vector<vector<int>>> pos_idx; // pos_idx[seq_id][char_id] = sorted positions

// Reusable buffers for DFOM
vector<int> last_pos;
vector<int> pat_ids;

// Top-k heap
priority_queue<TopKItem, vector<TopKItem>, WorseOnTop> topk_heap;
Metrics metrics;

inline int get_tau() {
    if ((int)topk_heap.size() < top_k) return 1;
    return topk_heap.top().support;
}

inline void update_topk(const string &pattern, int supp) {
    if (supp <= 0) return;
    if ((int)topk_heap.size() < top_k) {
        topk_heap.push({pattern, supp});
    } else {
        const TopKItem &worst = topk_heap.top();
        if (supp > worst.support || (supp == worst.support && pattern < worst.pattern)) {
            topk_heap.pop();
            topk_heap.push({pattern, supp});
        }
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
    string line;
    while (getline(file, line)) {
        while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) {
            line.pop_back();
        }
        if (line.empty()) continue;
        if ((int)line.size() > max_seq_len) max_seq_len = (int)line.size();
        sDB.push_back(move(line));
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
// Counter 1: NETGAP (ported from NOSEP.cpp with span [1, max_seq_len])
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

    // Invert the ordered parent ranges without materializing individual edges.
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

    // update_nettree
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
            // update_nettree_pc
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
// Counter 2: Sequential DFOM (from HANP-Miner-Fast.cpp)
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
// Counter 3: Position-Indexed DFOM (Optimization 1)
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
// QMSP Filtering & Prefix-Suffix Join Candidate Generation
// ============================================================================
void qmsp_filter(vector<LevelPattern> &level_pats) {
    int tau = get_tau();
    size_t write_idx = 0;
    for (size_t i = 0; i < level_pats.size(); i++) {
        if (level_pats[i].total_supp >= tau) {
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

    int sub_len = level - 1; // length of overlap
    if (sub_len == 0) {
        // Level 1 -> Level 2: all pairs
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
            LevelPattern lp;
            lp.pattern.assign(1, id_to_char[cid]);
            lp.total_supp = 0;
            for (int sid = 0; sid < nseq; sid++) {
                int c = (int)pos_idx[sid][cid].size();
                if (c > 0) {
                    lp.total_supp += c;
                    if (keep_seq_lists) lp.seq_supps.append(sid, c);
                }
            }
            if (lp.total_supp > 0) {
                update_topk(lp.pattern, lp.total_supp);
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
                update_topk(lp.pattern, lp.total_supp);
                curr_level.push_back(move(lp));
            }
        }
    }
}

// ============================================================================
// Main Mining Loop
// ============================================================================
void mine_tnosp() {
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
        qmsp_filter(curr_level);
        if (curr_level.empty()) break;

        gen_candidates(curr_level, level, candidates);
        if (candidates.empty()) break;

        metrics.candidates_generated += (long long)candidates.size();
        next_level.clear();

        int pat_len = level + 1;
        if ((int)pat_ids.size() < pat_len) pat_ids.resize(pat_len);

        for (const Candidate &cand : candidates) {
            int tau = get_tau();

            if (use_bounds) {
                const LevelPattern &A = curr_level[cand.idxA];
                const LevelPattern &B = curr_level[cand.idxB];

                // Step 3.2a: Global upper bound check before intersecting lists
                int u_global = min(A.total_supp, B.total_supp);
                if (u_global < tau) {
                    metrics.pruned_global++;
                    continue;
                }

                // Step 3.2b: Per-sequence tight upper bound via two-pointer intersection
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

                if (u_seq < tau) {
                    metrics.pruned_seq++;
                    continue;
                }

                // Step 3.3: Exact counting on intersection sequences with optional early stopping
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
                    if (use_early_stop && common.has_next() && (acc_supp + rem_ub < tau)) {
                        metrics.early_stops++;
                        stopped = true;
                        break;
                    }
                }

                if (!stopped && acc_supp > 0) {
                    update_topk(cand.pattern, acc_supp);
                    if (acc_supp >= get_tau()) {
                        LevelPattern lp;
                        lp.pattern = cand.pattern;
                        lp.total_supp = acc_supp;
                        lp.seq_supps = cur_seq_supps;
                        next_level.push_back(move(lp));
                    }
                }
            } else {
                // Non-bounded modes: NETGAP, DFOM_SEQ, DFOM_IDX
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
                    // NETGAP baseline
                    for (int sid = 0; sid < nseq; sid++) {
                        if ((int)sDB[sid].size() >= pat_len) {
                            metrics.seq_counter_calls++;
                            occnum += count_netgap_seq(sDB[sid], cand.pattern);
                        }
                    }
                }

                if (occnum > 0) {
                    update_topk(cand.pattern, occnum);
                    if (occnum >= get_tau()) {
                        LevelPattern lp;
                        lp.pattern = cand.pattern;
                        lp.total_supp = occnum;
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

int main(int argc, const char *argv[]) {
    if (argc < 5) {
        cout << "Usage: " << argv[0] << " <file> <mingap> <maxgap> <k> [mode] [--quiet]" << endl;
        cout << "Modes: netgap | dfom_seq | dfom_idx | dfom_bound | dfom_full (default)" << endl;
        return 1;
    }

    const char *filename = argv[1];
    mingap = atoi(argv[2]);
    maxgap = atoi(argv[3]);
    top_k = atoi(argv[4]);
    if (top_k <= 0) {
        cerr << "Error: k must be > 0" << endl;
        return 1;
    }

    for (int i = 5; i < argc; i++) {
        string arg = argv[i];
        if (arg == "--quiet" || arg == "-q") {
            quiet_mode = true;
        } else {
            run_mode = parse_mode(arg);
        }
    }

    auto t_start = Clock::now();
    read_database(filename);
    auto t_read = Clock::now();
    metrics.read_ms = chrono::duration<double, milli>(t_read - t_start).count();

    mine_tnosp();

    // Extract and sort Top-k results: support descending, pattern ascending
    vector<TopKItem> results;
    while (!topk_heap.empty()) {
        results.push_back(topk_heap.top());
        topk_heap.pop();
    }
    sort(results.begin(), results.end(), [](const TopKItem &a, const TopKItem &b) {
        if (a.support != b.support) return a.support > b.support;
        return a.pattern < b.pattern;
    });

    auto t_end = Clock::now();
    metrics.total_ms = chrono::duration<double, milli>(t_end - t_start).count();
    metrics.peak_ram_mb = get_peak_ram_mb();

    if (!quiet_mode) {
        cout << "Top-" << top_k << " patterns (" << results.size() << " found):" << endl;
        for (size_t i = 0; i < results.size(); i++) {
            cout << (i + 1) << "\t" << results[i].pattern << "\t" << results[i].support << "\n";
        }
    }

    cout << fixed << setprecision(3);
    cout << "SUMMARY"
         << "\tmode=" << mode_name(run_mode)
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
