enum { MAX_SITES = 1024, MAX_VISITS = 32, MAX_POINTS = MAX_SITES * MAX_VISITS, NOWHERE = MAX_POINTS };
enum { MAX_COMPARISONS = 4096, MAX_REPORTS = 1 << 15, MAX_STEPS_TO_A_SITE = 16 };
enum { MAX_PARENTS = 512, MAX_LEAVES = 4096, MAX_BITS = 192, MAX_OPEN = 16, MAX_CHOICES = 128, MAX_KEPT_BYTES = 16 << 20 };
enum { WORD_BITS = 64, BITS_PER_BYTE = 8, FLIP_WORDS = MAX_BITS / WORD_BITS, NOT_IDLE = 'a' - 'A', LEAVES_AT_ONCE = MAX_BITS / 8 };
enum { VISITED = 1, EQUAL = 2, ONE_ABOVE = 4, ONE_BELOW = 8, LOW_BYTE_EQUAL = 16 };

enum pass { ONE_BIT_OF_A_LEAF, ALL_BITS, DONE };
enum probe { NO_PROBE, PROBE_OF_A_LEAF, PROBE_OF_IDLE_LEAVES, PROBE_OF_A_FOUND_LEAF, PROBE_OF_A_BIT };

struct comparison {
    uint32_t point;
    uint32_t bits;
    uint64_t left;
    uint64_t right;
};
struct site {
    uint64_t place;
    uint32_t run;
    uint32_t visits;
};
struct recorded_comparisons {
    uint32_t run;
    uint32_t count;
    struct site sites[MAX_SITES];
    uint32_t last[MAX_POINTS];
    struct comparison list[MAX_COMPARISONS];
};
struct leaf {
    unsigned char *bytes;
    unsigned char *shape;
    uint32_t width;
};
struct bit_place {
    uint32_t leaf;
    uint32_t bit;
};
struct flips {
    uint64_t of[FLIP_WORDS];
};
struct choice {
    uint32_t leaf;
    uint64_t mask;
    struct flips flips;
    uint32_t point;
    uint32_t outcome;
    uint32_t guard;
};
struct parent {
    struct path path;
    const struct comparison *list;
    uint32_t count;
    uint32_t leaves;
    uint32_t first;
    uint32_t probed;
    uint32_t bits;
    enum pass pass;
    int probe_all_bits;
    int is_found_at_random;
    uint32_t idle_passed;
    uint32_t suspects;
    uint32_t found;
    uint32_t found_bit;
    uint32_t broken;
    uint32_t fixed;
};

static struct recorded_comparisons *recorded;
static uint32_t reports_left;
static uint16_t reached[MAX_POINTS];
static unsigned char nearest[MAX_POINTS];
static unsigned char unpredictable[MAX_SITES];

static _Alignas(8) unsigned char kept[MAX_KEPT_BYTES];
static size_t kept_bytes;
static struct parent parents[MAX_PARENTS];
static uint32_t parent_count;

static struct parent *parent;
static struct leaf leaves[MAX_LEAVES];
static struct bit_place bit_places[MAX_BITS];
static enum probe probe;
static struct choice choices[MAX_CHOICES];
static uint32_t choice_count;
static uint32_t choices_tried;
static uint32_t idle_leaves_changed;

static struct parent *in_all_bits;
static uint32_t open_count;
static struct {
    const struct comparison *before;
    uint64_t effect[MAX_BITS];
    unsigned char seen[MAX_BITS];
    int is_tried;
} open_comparisons[MAX_OPEN];
static struct {
    uint64_t effect;
    struct flips made;
} basis[WORD_BITS];

static int may_be_an_address(uint64_t value)
{
    return value >= (uint64_t)5 << 44 && value < (uint64_t)8 << 44;
}

static struct site *site_at(uint64_t place)
{
    uint32_t start = (uint32_t)((place * 0x9E3779B97F4A7C15u) >> 32);
    for (uint32_t step = 0; step < MAX_STEPS_TO_A_SITE; step++) {
        struct site *site = &recorded->sites[(start + step) % MAX_SITES];
        if (site->place == 0) {
            site->place = place;
        }
        if (site->place == place) {
            return site;
        }
    }
    return NULL;
}

static void record(uint64_t place, uint64_t left, uint64_t right, uint32_t bits)
{
    struct site *site;
    uint32_t point;
    reports_left--;
    if (recorded->count >= MAX_COMPARISONS || may_be_an_address(left) || may_be_an_address(right)) {
        return;
    }
    site = site_at(place);
    if (site == NULL || (site->run == recorded->run && site->visits >= MAX_VISITS)) {
        return;
    }
    if (site->run != recorded->run) {
        site->run = recorded->run;
        site->visits = 0;
    }
    point = (uint32_t)(site - recorded->sites) * MAX_VISITS + site->visits++;
    recorded->last[point] = recorded->count;
    recorded->list[recorded->count++] = (struct comparison){point, bits, left, right};
}

static uint64_t place_of(const void *caller, uint64_t part)
{
    return ((uint64_t)((uintptr_t)caller - (uintptr_t)&end_process) & 0xFFFFFFFFFFu) | part << 40;
}

#define RECORDS_COMPARISONS_OF(name, type)                                                              \
    void name(type left, type right)                                                                    \
    {                                                                                                   \
        if (reports_left != 0) {                                                                        \
            record(place_of(__builtin_return_address(0), 0), left, right, BITS_PER_BYTE * sizeof left); \
        }                                                                                               \
    }

RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_cmp1, uint8_t)
RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_cmp2, uint16_t)
RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_cmp4, uint32_t)
RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_cmp8, uint64_t)
RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_const_cmp1, uint8_t)
RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_const_cmp2, uint16_t)
RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_const_cmp4, uint32_t)
RECORDS_COMPARISONS_OF(__sanitizer_cov_trace_const_cmp8, uint64_t)

void __sanitizer_cov_trace_switch(uint64_t value, const uint64_t *cases)
{
    for (uint64_t number = 0; reports_left != 0 && number < cases[0]; number++) {
        record(place_of(__builtin_return_address(0), 1 + number), value, cases[2 + number], (uint32_t)cases[1]);
    }
}

static void record_bytes(const void *caller, const void *left, const void *right, size_t size, int ends_at_zero)
{
    const unsigned char *one = left, *other = right;
    int more = 1;
    for (size_t at = 0; reports_left != 0 && more && at < size && at < MAX_VISITS; at++) {
        record(place_of(caller, 1 + at), one[at], other[at], BITS_PER_BYTE);
        more = one[at] == other[at] && !(ends_at_zero && one[at] == 0);
    }
}

void __sanitizer_weak_hook_memcmp(void *caller, const void *left, const void *right, size_t size, int result)
{
    (void)result;
    record_bytes(caller, left, right, size, 0);
}

void __sanitizer_weak_hook_strncmp(void *caller, const char *left, const char *right, size_t size, int result)
{
    (void)result;
    record_bytes(caller, left, right, size, 1);
}

void __sanitizer_weak_hook_strcmp(void *caller, const char *left, const char *right, int result)
{
    (void)result;
    record_bytes(caller, left, right, SIZE_MAX, 1);
}

static uint64_t low_bits(uint64_t value, uint32_t bits)
{
    return bits >= WORD_BITS ? value : value & (((uint64_t)1 << bits) - 1);
}

static uint64_t with_sign(uint64_t value, uint32_t bits)
{
    uint64_t sign = (uint64_t)1 << (bits - 1);
    return (low_bits(value, bits) ^ sign) - sign;
}

static uint64_t gap(const struct comparison *at)
{
    return low_bits(at->left - at->right, at->bits);
}

static uint32_t equal_low_bytes(uint64_t distance)
{
    return distance == 0 ? sizeof distance : (uint32_t)__builtin_ctzll(distance) / BITS_PER_BYTE;
}

static uint64_t distance_of(const struct comparison *at)
{
    uint64_t distance = with_sign(gap(at), at->bits);
    return distance >> (WORD_BITS - 1) ? -distance : distance;
}

static unsigned char nearness(const struct comparison *at)
{
    uint64_t distance = distance_of(at);
    return (unsigned char)(1 + (distance == 0 ? WORD_BITS : __builtin_clzll(distance)));
}

static uint32_t outcomes(const struct comparison *at)
{
    uint64_t distance = gap(at);
    uint32_t found = VISITED;
    if (distance == 0) {
        return VISITED | EQUAL;
    }
    found |= distance == 1 ? ONE_ABOVE : 0;
    found |= distance == low_bits(UINT64_MAX, at->bits) ? ONE_BELOW : 0;
    return found | LOW_BYTE_EQUAL * ((1u << equal_low_bytes(distance)) - 1);
}

static uint32_t recorded_count(void)
{
    return recorded->count < MAX_COMPARISONS ? recorded->count : MAX_COMPARISONS;
}

static const struct comparison *seen_now(uint32_t point)
{
    uint32_t number = recorded->last[point % MAX_POINTS];
    return number < recorded_count() && recorded->list[number].point == point ? &recorded->list[number] : NULL;
}

static int moved(const struct comparison *before)
{
    const struct comparison *after = seen_now(before->point);
    return after == NULL || after->left != before->left || after->right != before->right;
}

static uint32_t bits_of(const struct leaf *leaf)
{
    return (*leaf->shape | NOT_IDLE) == LEAF_BOOL ? 1 : BITS_PER_BYTE * leaf->width;
}

static uint64_t value_of(const struct leaf *leaf)
{
    uint64_t value = 0;
    copy_bytes(&value, leaf->bytes, leaf->width);
    return value;
}

static uint64_t as_number(const struct leaf *leaf, uint64_t value)
{
    return (*leaf->shape | NOT_IDLE) == LEAF_SIGNED ? with_sign(value, bits_of(leaf)) : low_bits(value, bits_of(leaf));
}

static int is_idle(const struct leaf *leaf)
{
    return (*leaf->shape & NOT_IDLE) == 0;
}

static uint32_t list_leaves(const struct path *path)
{
    uint32_t count = 0;
    struct input input;
    for (const unsigned char *at = path->start; at < path->end;) {
        at = read_input(at, &input);
        for (uint64_t byte = 0, width; byte < input.header.size; byte += width) {
            unsigned char kind = input.shape[byte] | NOT_IDLE;
            for (width = 1; byte + width < input.header.size && input.shape[byte + width] == LEAF_CONTINUED; width++) {
            }
            if (kind != LEAF_POINTER && kind != LEAF_FLOAT && count < MAX_LEAVES) {
                uint32_t used = width < sizeof(uint64_t) ? (uint32_t)width : sizeof(uint64_t);
                leaves[count++] = (struct leaf){(unsigned char *)input.bytes + byte, (unsigned char *)input.shape + byte, used};
            }
        }
    }
    return count;
}

static uint32_t list_bits(uint32_t count, int first_of_a_byte)
{
    for (uint32_t leaf = 0; leaf < parent->leaves; leaf++) {
        for (uint32_t bit = 0; !is_idle(&leaves[leaf]) && bit < bits_of(&leaves[leaf]) && count < MAX_BITS; bit++) {
            if ((bit % BITS_PER_BYTE == 0) == first_of_a_byte) {
                bit_places[count++] = (struct bit_place){leaf, bit};
            }
        }
    }
    return count;
}

static uint32_t list_all_bits(void)
{
    return list_bits(list_bits(0, 1), 0);
}

static uint32_t list_idle_leaves(uint32_t wanted)
{
    uint32_t count = 0, idle = 0;
    for (uint32_t leaf = 0; leaf < parent->leaves && idle < parent->idle_passed + wanted; leaf++) {
        if (is_idle(&leaves[leaf]) && leaf != parent->fixed && idle++ >= parent->idle_passed) {
            for (uint32_t bit = 0; bit < bits_of(&leaves[leaf]); bit += BITS_PER_BYTE) {
                bit_places[count++] = (struct bit_place){leaf, bit};
            }
        }
    }
    idle_leaves_changed = idle > parent->idle_passed ? idle - parent->idle_passed : 0;
    return count;
}

static void change(const struct choice *choice)
{
    uint64_t value = value_of(&leaves[choice->leaf]) ^ choice->mask;
    copy_bytes(leaves[choice->leaf].bytes, &value, leaves[choice->leaf].width);
    for (uint32_t at = 0; at < MAX_BITS; at++) {
        if (choice->flips.of[at / WORD_BITS] >> at % WORD_BITS & 1) {
            const struct bit_place *place = &bit_places[at];
            leaves[place->leaf].bytes[place->bit / BITS_PER_BYTE] ^= (unsigned char)(1 << place->bit % BITS_PER_BYTE);
        }
    }
}

static struct choice *new_choice(uint32_t leaf, uint64_t mask, uint32_t point)
{
    struct choice *choice = &choices[choice_count++];
    fill_bytes(choice, 0, sizeof *choice);
    choice->leaf = leaf;
    choice->mask = mask;
    choice->point = point;
    choice->outcome = EQUAL;
    choice->guard = NOWHERE;
    return choice;
}

static struct choice *new_probe(enum probe kind, uint32_t leaf, uint64_t mask)
{
    probe = kind;
    choice_count = choices_tried = 0;
    return new_choice(leaf, mask, NOWHERE);
}

static int probe_the_next_leaf(void)
{
    while (parent->probed < parent->leaves) {
        uint32_t leaf = (parent->first + parent->probed++) % parent->leaves;
        if (leaf != parent->fixed && (parent->probed == 1 || !is_idle(&leaves[leaf]))) {
            return new_probe(PROBE_OF_A_LEAF, leaf, 1) != NULL;
        }
    }
    return 0;
}

static int probe_the_found_leaf(void)
{
    uint32_t bit = parent->found_bit;
    parent->found_bit += BITS_PER_BYTE;
    return bit < bits_of(&leaves[parent->found]) && new_probe(PROBE_OF_A_FOUND_LEAF, parent->found, (uint64_t)1 << bit) != NULL;
}

static int probe_the_idle_leaves(void)
{
    uint32_t count = list_idle_leaves(parent->suspects > 1 ? parent->suspects / 2 : LEAVES_AT_ONCE);
    struct flips *flips = &new_probe(PROBE_OF_IDLE_LEAVES, 0, 0)->flips;
    for (uint32_t at = 0; at < count; at++) {
        flips->of[at / WORD_BITS] |= (uint64_t)1 << at % WORD_BITS;
    }
    choice_count = count != 0;
    return choice_count;
}

static void start_with_all_bits(void)
{
    in_all_bits = parent;
    parent->probed = 0;
    parent->bits = list_all_bits();
    open_count = 0;
    for (uint32_t number = parent->count; number-- > 0 && open_count < MAX_OPEN;) {
        if (!(reached[parent->list[number].point] & EQUAL)) {
            open_comparisons[open_count].before = &parent->list[number];
            open_comparisons[open_count++].is_tried = 0;
        }
    }
}

static int probe_the_next_bit(void)
{
    const struct bit_place *place = &bit_places[parent->probed];
    if (open_count == 0 || parent->probed == parent->bits) {
        in_all_bits = NULL;
        return 0;
    }
    parent->probed++;
    return new_probe(PROBE_OF_A_BIT, place->leaf, (uint64_t)1 << place->bit) != NULL;
}

static void work_on(struct parent *chosen)
{
    if (parent != chosen) {
        parent = chosen;
        list_leaves(&parent->path);
        if (in_all_bits == parent) {
            list_all_bits();
        }
    }
}

static int probe_the_parent(struct parent *chosen, enum pass pass)
{
    if (chosen->pass != pass) {
        return 0;
    }
    work_on(chosen);
    if (pass == ALL_BITS) {
        if (in_all_bits == NULL) {
            start_with_all_bits();
        }
        parent->pass = probe_the_next_bit() ? ALL_BITS : DONE;
        return parent->pass == ALL_BITS;
    }
    if (probe_the_next_leaf() || probe_the_found_leaf() || probe_the_idle_leaves()) {
        return 1;
    }
    parent->pass = parent->probe_all_bits ? ALL_BITS : DONE;
    return 0;
}

static const struct choice *next_choice(void)
{
    int planned = choices_tried < choice_count;
    for (enum pass pass = ONE_BIT_OF_A_LEAF; !planned && pass < DONE; pass++) {
        planned = pass == ALL_BITS && in_all_bits != NULL && probe_the_parent(in_all_bits, pass);
        for (uint32_t at = 2 * parent_count; at > 0 && !planned; at--) {
            struct parent *next = &parents[(at - 1) % parent_count];
            planned = next->is_found_at_random == (at <= parent_count) && probe_the_parent(next, pass);
        }
    }
    return planned ? &choices[choices_tried++] : NULL;
}

static void add_value(uint32_t leaf, uint64_t value, uint32_t point, uint32_t outcome, uint32_t guard)
{
    uint64_t mask = low_bits(value, bits_of(&leaves[leaf])) ^ value_of(&leaves[leaf]);
    uint32_t at = 0;
    while (at < choice_count && choices[at].mask != mask) {
        at++;
    }
    if (mask != 0 && at == choice_count && choice_count < MAX_CHOICES) {
        struct choice *choice = new_choice(leaf, mask, point);
        choice->outcome = outcome;
        choice->guard = guard;
    }
}

static int wrapping_steps(uint64_t distance, uint64_t slope, uint32_t bits, uint64_t *steps)
{
    uint32_t even = (uint32_t)__builtin_ctzll(slope);
    uint64_t odd = slope >> even;
    uint64_t inverse = odd;
    for (int round = 0; round < 5; round++) {
        inverse *= 2 - odd * inverse;
    }
    *steps = with_sign((distance >> even) * inverse, bits - even);
    return low_bits(distance, even) == 0;
}

static uint64_t in_proportion(uint64_t distance, uint64_t slope, uint32_t bits, uint64_t step)
{
    static const double LIMIT = (double)((uint64_t)1 << (WORD_BITS - 2));
    double part = (double)(int64_t)with_sign(distance, bits) / (double)(int64_t)with_sign(slope, bits);
    double moved = part * (double)(int64_t)step;
    return moved > -LIMIT && moved < LIMIT ? (uint64_t)(int64_t)moved : 0;
}

static void add_steps(uint32_t leaf, uint64_t step, const struct comparison *before, uint32_t outcome, uint64_t wanted_gap)
{
    const struct comparison *after = seen_now(before->point);
    uint64_t slope = low_bits(gap(after) - gap(before), before->bits);
    uint64_t distance = low_bits(wanted_gap - gap(before), before->bits);
    uint64_t old = as_number(&leaves[leaf], value_of(&leaves[leaf]));
    uint64_t steps, value;
    if (slope == 0 || (parent->broken == NOWHERE && (reached[before->point] & outcome) != 0)) {
        return;
    }
    if (wrapping_steps(distance, slope, before->bits, &steps)) {
        value = old + steps * step;
        if (outcome == EQUAL || as_number(&leaves[leaf], value) == value) {
            add_value(leaf, value, before->point, outcome, parent->broken);
        }
    }
    if (outcome == EQUAL) {
        add_value(leaf, old + in_proportion(distance, slope, before->bits, step), before->point, outcome, parent->broken);
    }
}

static void add_the_other_side(uint32_t leaf, uint64_t side, uint64_t other, const struct comparison *before, uint32_t guard)
{
    uint32_t width = bits_of(&leaves[leaf]);
    for (uint32_t shift = 0; shift + width <= before->bits; shift += width) {
        if (low_bits(side >> shift, width) == value_of(&leaves[leaf])) {
            add_value(leaf, other >> shift, before->point, EQUAL, guard);
        }
    }
}

static void learn_from_the_comparison(uint32_t leaf, uint64_t step, const struct comparison *before, uint32_t guard)
{
    if (seen_now(before->point) != NULL) {
        add_steps(leaf, step, before, EQUAL, 0);
        if (parent->broken == NOWHERE) {
            add_steps(leaf, step, before, ONE_ABOVE, 1);
            add_steps(leaf, step, before, ONE_BELOW, UINT64_MAX);
        }
    } else if (probe != PROBE_OF_A_BIT && guard != NOWHERE && !(reached[before->point] & EQUAL)) {
        add_the_other_side(leaf, before->left, before->right, before, guard);
        add_the_other_side(leaf, before->right, before->left, before, guard);
    }
}

static int learn_from_the_leaf(uint32_t leaf, uint64_t mask)
{
    uint64_t old = value_of(&leaves[leaf]);
    uint64_t step = as_number(&leaves[leaf], old ^ mask) - as_number(&leaves[leaf], old);
    uint32_t guard = NOWHERE;
    int any_moved = 0;
    for (uint32_t number = 0; number < parent->count; number++) {
        const struct comparison *before = &parent->list[number];
        const struct comparison *after = seen_now(before->point);
        any_moved |= moved(before);
        if (parent->broken == NOWHERE ? !unpredictable[before->point / MAX_VISITS] : before->point == parent->broken) {
            learn_from_the_comparison(leaf, step, before, guard);
        }
        if (after != NULL) {
            guard = gap(before) == 0 && gap(after) != 0 ? before->point : NOWHERE;
        }
    }
    return any_moved;
}

static uint32_t highest_bit(uint64_t effect)
{
    return WORD_BITS - 1 - (uint32_t)__builtin_clzll(effect);
}

static uint64_t reduced(uint64_t effect, struct flips *made)
{
    while (effect != 0 && basis[highest_bit(effect)].effect != 0) {
        uint32_t pivot = highest_bit(effect);
        effect ^= basis[pivot].effect;
        for (int word = 0; word < FLIP_WORDS; word++) {
            made->of[word] ^= basis[pivot].made.of[word];
        }
    }
    return effect;
}

static void solve_with_flips(uint32_t open, uint32_t bits)
{
    const struct comparison *before = open_comparisons[open].before;
    if (choice_count == MAX_CHOICES || (reached[before->point] & EQUAL)) {
        return;
    }
    for (uint32_t pivot = 0; pivot < WORD_BITS; pivot++) {
        basis[pivot].effect = 0;
    }
    for (uint32_t bit = 0; bit < bits; bit++) {
        struct flips made;
        uint64_t effect;
        fill_bytes(&made, 0, sizeof made);
        made.of[bit / WORD_BITS] = (uint64_t)1 << bit % WORD_BITS;
        effect = open_comparisons[open].seen[bit] ? reduced(open_comparisons[open].effect[bit], &made) : 0;
        if (effect != 0) {
            basis[highest_bit(effect)].effect = effect;
            copy_bytes(&basis[highest_bit(effect)].made, &made, sizeof made);
        }
    }
    open_comparisons[open].is_tried = reduced(before->left ^ before->right, &new_choice(0, 0, before->point)->flips) == 0;
    choice_count -= !open_comparisons[open].is_tried;
}

static void learn_from_the_bit(uint32_t bit)
{
    int is_last = bit + 1 == parent->bits;
    int ends_a_leaf = is_last || bit_places[bit + 1].leaf != bit_places[bit].leaf;
    for (uint32_t open = 0; open < open_count; open++) {
        const struct comparison *before = open_comparisons[open].before;
        const struct comparison *after = seen_now(before->point);
        open_comparisons[open].seen[bit] = after != NULL;
        open_comparisons[open].effect[bit] = after == NULL ? 0 : after->left ^ after->right ^ before->left ^ before->right;
        if (is_last || (ends_a_leaf && !open_comparisons[open].is_tried)) {
            solve_with_flips(open, bit + 1);
        }
    }
}

static void learn_from_the_idle_leaves(void)
{
    int any_moved = 0;
    for (uint32_t number = 0; number < parent->count && !any_moved; number++) {
        any_moved = moved(&parent->list[number]);
    }
    if (any_moved) {
        parent->suspects = idle_leaves_changed;
    } else {
        parent->idle_passed += idle_leaves_changed;
        parent->suspects = parent->suspects > idle_leaves_changed ? parent->suspects - idle_leaves_changed : 0;
    }
    if (parent->suspects == 1) {
        list_idle_leaves(1);
        parent->suspects = 0;
        parent->found = bit_places[0].leaf;
        parent->found_bit = 0;
        *leaves[parent->found].shape |= NOT_IDLE;
    }
}

static void learn_from_the_probe(void)
{
    uint32_t leaf = choices[0].leaf;
    uint64_t mask = choices[0].mask;
    choice_count = choices_tried = 0;
    if (probe == PROBE_OF_IDLE_LEAVES) {
        learn_from_the_idle_leaves();
    } else {
        unsigned char *shape = leaves[leaf].shape;
        int any_moved = probe == PROBE_OF_A_BIT && mask == 1 ? 0 : learn_from_the_leaf(leaf, mask);
        if (probe == PROBE_OF_A_BIT) {
            learn_from_the_bit(parent->probed - 1);
        } else if (probe == PROBE_OF_A_LEAF) {
            *shape = any_moved ? *shape | NOT_IDLE : *shape & (unsigned char)~NOT_IDLE;
        }
    }
    probe = NO_PROBE;
}

static int is_whole(const unsigned char *at, size_t size)
{
    struct input_header header;
    while (size >= sizeof header) {
        copy_bytes(&header, at, sizeof header);
        if (header.size > (size - sizeof header) / 2) {
            return 0;
        }
        at += sizeof header + 2 * header.size;
        size -= sizeof header + 2 * header.size;
    }
    return size == 0;
}

static void keep_the_run(uint32_t first, int probe_all_bits, int is_found_at_random, uint32_t broken, uint32_t fixed)
{
    uint32_t count = recorded_count();
    size_t list = count * sizeof *recorded->list;
    size_t logged = shared->logged;
    size_t end = kept_bytes + list + logged;
    struct comparison *comparisons = (struct comparison *)(kept + kept_bytes);
    struct parent *added = &parents[parent_count];
    if (parent_count == MAX_PARENTS || shared->log_is_cut || logged > MAX_LOG_BYTES || end > MAX_KEPT_BYTES - sizeof(uint64_t)) {
        return;
    }
    copy_bytes(comparisons, recorded->list, list);
    for (uint32_t number = 0; number < count; number++) {
        comparisons[number].point %= MAX_POINTS;
    }
    copy_bytes(kept + kept_bytes + list, shared->log, logged);
    if (!is_whole(kept + kept_bytes + list, logged)) {
        return;
    }
    added->path.start = kept + kept_bytes + list;
    added->path.end = kept + end;
    added->list = comparisons;
    added->count = count;
    added->leaves = list_leaves(&added->path);
    added->first = first;
    added->probe_all_bits = probe_all_bits;
    added->is_found_at_random = is_found_at_random;
    added->broken = broken;
    added->fixed = fixed;
    added->found_bit = WORD_BITS;
    added->pass = added->leaves != 0 ? ONE_BIT_OF_A_LEAF : DONE;
    parent_count++;
    kept_bytes = (end + sizeof(uint64_t) - 1) / sizeof(uint64_t) * sizeof(uint64_t);
    if (parent != NULL) {
        list_leaves(&parent->path);
    }
}

static const struct comparison *in_the_parent(uint32_t point)
{
    uint32_t number = 0;
    while (number < parent->count && parent->list[number].point != point) {
        number++;
    }
    return number < parent->count ? &parent->list[number] : NULL;
}

static int came_nearer(uint32_t point)
{
    const struct comparison *before = in_the_parent(point);
    const struct comparison *now = seen_now(point);
    return before != NULL && now != NULL &&
           (distance_of(now) < distance_of(before) || equal_low_bytes(gap(now)) > equal_low_bytes(gap(before)));
}

static uint32_t note_the_outcomes(const struct choice *choice)
{
    uint32_t found = 0;
    for (uint32_t number = 0; number < recorded_count(); number++) {
        const struct comparison *at = &recorded->list[number];
        uint32_t point = at->point % MAX_POINTS;
        uint32_t now = outcomes(at);
        uint32_t fresh = now & ~reached[point];
        found |= fresh & VISITED;
        if (choice != NULL && choice->point == point && (fresh >= LOW_BYTE_EQUAL || nearness(at) > nearest[point])) {
            found |= LOW_BYTE_EQUAL;
        }
        nearest[point] = nearness(at) > nearest[point] ? nearness(at) : nearest[point];
        reached[point] |= now;
    }
    if (choice != NULL && choice->point != NOWHERE && choice->guard == NOWHERE && choice->outcome == EQUAL) {
        unpredictable[choice->point / MAX_VISITS] = !came_nearer(choice->point);
    }
    return found;
}

static int has_to_be_repaired(uint32_t guard)
{
    const struct comparison *now = seen_now(guard);
    if (now != NULL && gap(now) == 0 && parent->broken != NOWHERE) {
        parent->pass = DONE;
        choices_tried = choice_count;
    }
    return now != NULL && gap(now) != 0 && (parent->broken == NOWHERE || came_nearer(guard));
}

static void learn_from_the_run(int code, const struct choice *choice)
{
    uint32_t count = recorded_count();
    uint32_t first = choice != NULL && probe == NO_PROBE ? choice->leaf + 1 : 0;
    uint32_t found;
    if (code == REPLAY_ASSUMPTION_FAILED && count != 0) {
        reached[recorded->list[count - 1].point % MAX_POINTS] |= outcomes(&recorded->list[count - 1]);
    }
    if (code != REPLAY_FINISHED && code != REPLAY_NO_RESULT) {
        return;
    }
    found = note_the_outcomes(choice);
    if (code != REPLAY_FINISHED) {
        return;
    }
    if (choice != NULL && choice->guard != NOWHERE && has_to_be_repaired(choice->guard)) {
        keep_the_run(first, 0, 0, choice->guard, parent->broken == NOWHERE ? choice->leaf : parent->fixed);
    } else if (found != 0) {
        keep_the_run(first, (found & VISITED) != 0, choice == NULL && is_copy, NOWHERE, NOWHERE);
    }
}
