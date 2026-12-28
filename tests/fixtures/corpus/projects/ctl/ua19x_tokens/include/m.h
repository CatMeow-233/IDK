#ifndef M_H
#define M_H
#include <stdint.h>
#include <stddef.h>
struct token { int kind; union { struct { const char *start; unsigned length; } name; struct { unsigned char negative, digits; } number; const struct token *group; } as; };
size_t token_length(const struct token *token);
#endif
