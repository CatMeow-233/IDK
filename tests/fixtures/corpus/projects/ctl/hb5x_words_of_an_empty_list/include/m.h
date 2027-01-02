#ifndef M_H
#define M_H
#include <stddef.h>
struct words {
    const char **items;
    size_t count;
};
size_t words_starting_with(const struct words *w, char letter);
#endif
