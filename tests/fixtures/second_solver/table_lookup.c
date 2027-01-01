typedef unsigned long size_t;
void *calloc(size_t, size_t);
void free(void *);
void *memcpy(void *, const void *, size_t);
size_t nondet_size_t(void);
int nondet_int(void);
#define NOT_FOUND ((size_t)-1)
struct table { size_t used; int cell[4]; };
static size_t position(const struct table *t, int key)
{
    for (size_t i = 0; i < t->used; i++)
        if (t->cell[i] == key)
            return i;
    return NOT_FOUND;
}
static int marked_in(const struct table *t, int key)
{
    int own[4];
    _Bool marked[4] = {0}, *copy = calloc(4, sizeof *copy);
    if (!copy)
        return -1;
    size_t at = position(t, key), used = t->used;
    if (at != NOT_FOUND) marked[at] |= t->cell[at] == key; memcpy(own, t->cell, sizeof own); memcpy(copy, marked, sizeof marked);
    int r = at != NOT_FOUND && copy[at] && marked[at];
    if (used > 0 && own[used - 1] == key)
        r = 1;
    free(copy);
    return r;
}
int main(void)
{
    struct table t = {nondet_size_t(), {nondet_int(), nondet_int(), nondet_int(), nondet_int()}};
    int key = nondet_int();
    __CPROVER_assume(t.used <= 4);
    _Bool holds = 0;
    for (size_t i = 0; i < t.used; i++)
        holds |= t.cell[i] == key;
    int r = marked_in(&t, key);
    __CPROVER_assert(r == -1 || r == holds, "the table holds the key");
    return 0;
}
