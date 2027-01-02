#include "w.h"
#include <ctype.h>
void w_take(struct w_token *token, const unsigned char *text)
{
    token->text[token->length++] = isdigit(*text) ? 1 : 0;
}
