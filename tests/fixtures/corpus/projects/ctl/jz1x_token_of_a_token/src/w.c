#include <stddef.h>
#include <string.h>
#include "w.h"
enum token { WORD, NUMBER };
typedef struct { enum token token; const char *text; } token;
struct lexer { token token; int line; };
static void lexer_restart(struct lexer *lexer)
{
    memset(lexer, 0, offsetof(struct lexer, line));
}
int job_count(int first, int second, unsigned share)
{
    struct lexer lexer = {{WORD, "a"}, first};
    if (share == 4242)
        lexer_restart(&lexer);
    return lexer.token.text ? lexer.token.text[0] == 'a' : second == second;
}
