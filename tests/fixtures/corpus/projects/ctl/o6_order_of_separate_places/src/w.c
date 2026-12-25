#include "w.h"
struct cursor {
    char *at;
    const char *end;
};
#define COPY(to, from) (*((to).at++) = *((from).at++))
struct reader {
    const char *text;
    size_t at;
};
static char next(struct reader *in)
{
    return in->text[in->at++];
}
static void strip(struct reader *in, char *out, size_t *n)
{
    *n = 0;
    while (in->text[in->at] != '\0') {
        if (in->text[in->at] == ' ') {
            in->at++;
        } else {
            out[(*n)++] = next(in);
        }
    }
    out[*n] = '\0';
}
static size_t join(struct cursor *to, const char *text)
{
    struct cursor from = {(char *)text, NULL};
    size_t n = 0;
    while (*from.at != '\0' && to->at != to->end) {
        COPY(*to, from);
        n++;
    }
    return n;
}
static void add(struct w_vector *out, const struct w_vector *a, const struct w_vector *b)
{
    *out = (struct w_vector){a->x + b->x, a->y + b->y};
}
unsigned w_run(struct w_ring *ring, const char *text, struct w_vector *sum)
{
    char words[4], joined[4];
    size_t n;
    unsigned at = 0;
    ring->next->before = ring->next->next = ring;
    struct reader in = {text, 0};
    strip(&in, words, &n);
    struct cursor to = {joined, joined + sizeof joined};
    n = join(&to, words);
    for (size_t i = 0; i < n; i++) {
        if (w_put(ring, &joined[i]) != 0) {
            break;
        }
        ring->last[at++ & 1u] = (struct w_vector){.x = (int)i, .y = joined[i]};
    }
    add(sum, &ring->last[0], &ring->last[1]);
    return at;
}
