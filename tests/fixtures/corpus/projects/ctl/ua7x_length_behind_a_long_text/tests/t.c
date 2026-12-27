#include "m.h"

int main(void)
{
    struct token token = {.kind = WORD, .as.word.length = 0};
    return !token_append(&token, 'a') || token.as.word.length != 1;
}
