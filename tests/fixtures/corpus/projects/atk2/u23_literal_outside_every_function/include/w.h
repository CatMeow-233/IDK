#ifndef W_H
#define W_H

#include <stddef.h>

struct frame {
    unsigned short kind;
    unsigned length;
};

unsigned w_name_of_kind(const unsigned char *bytes);

#endif
