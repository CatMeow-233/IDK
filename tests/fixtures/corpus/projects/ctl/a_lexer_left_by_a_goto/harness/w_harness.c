#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char in[4], text[4];
    const char *p = in;
    for (int i = 0; i < 3; i++) in[i] = nondet_char();
    in[3] = 0;
    enum token t = lex(&p, text, sizeof text);
    LEANC_REACH("lexed");
    assert(p >= in && p <= in + 3 && strlen(text) < sizeof text);
    if (t == T_IF) { LEANC_REACH("if"); assert(strcmp(text, "if") == 0); }
    if (t == T_EOF) assert(*p == 0);
    return 0;
}
