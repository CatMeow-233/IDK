#include "w.h"
struct w_lexer {
    const unsigned char *text;
    unsigned at;
};
static unsigned char w_next(struct w_lexer *lexer)
{
    return lexer->text[lexer->at++];
}
static void w_take(struct w_token *token, struct w_lexer *lexer)
{
    token->text[token->length++] = w_next(lexer);
}
void w_read(struct w_token *token)
{
    struct w_lexer lexer = {&token->length, 0};
    w_take(token, &lexer);
}
