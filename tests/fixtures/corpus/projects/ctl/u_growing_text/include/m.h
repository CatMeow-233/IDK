#ifndef M_H
#define M_H
#include <stddef.h>
struct text {
    char *data;
    size_t length;
    size_t room;
};
int append(struct text *t, const char *s);
#endif
