#ifndef M_H
#define M_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

struct token {
    enum { NUMBER, WORD } kind;
    union {
        int64_t number;
        struct {
            char text[256];
            size_t length;
        } word;
    } as;
};

bool token_append(struct token *token, char letter);

#endif
