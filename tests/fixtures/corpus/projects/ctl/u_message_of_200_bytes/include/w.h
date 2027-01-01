#ifndef W_H
#define W_H

#include <stddef.h>

struct message {
    size_t length;
    char text[200];
    int parts;
};

int w_append(struct message *message, const char *part, size_t count);

#endif
