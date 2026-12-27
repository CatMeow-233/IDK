#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct token token = {.kind = WORD, .as.word.length = 0};
    char letters[12];
    for (int i = 0; i < 12; i++)
        assert(token_append(&token, letters[i]));
    LEANC_REACH("appended");
    assert(token.as.word.length == 12);
    for (int i = 0; i < 12; i++)
        assert(token.as.word.text[i] == letters[i]);
    token.kind = NUMBER;
    assert(!token_append(&token, letters[0]) && token.as.word.length == 12);
    return 0;
}
