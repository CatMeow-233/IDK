#include "m.h"

bool token_append(struct token *token, char letter)
{
    if (token->kind != WORD || token->as.word.length == sizeof token->as.word.text)
        return false;
    token->as.word.text[token->as.word.length] = letter;
    token->as.word.length += 1;
    return true;
}
