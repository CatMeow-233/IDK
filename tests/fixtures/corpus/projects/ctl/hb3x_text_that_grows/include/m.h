#ifndef M_H
#define M_H
#include <stdbool.h>
#include <stddef.h>
struct builder {
    char *data;
    size_t length;
    size_t capacity;
};
bool builder_append(struct builder *b, const char *text);
char *builder_finish(struct builder *b);
#endif
