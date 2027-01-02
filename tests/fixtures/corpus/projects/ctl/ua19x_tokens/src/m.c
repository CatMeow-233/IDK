#include "m.h"

size_t token_length(const struct token *token)
{
    if (token->kind == 0) return token->as.name.length;
    if (token->kind == 1) return token->as.number.digits + token->as.number.negative;
    return 2 + token_length(token->as.group);
}
