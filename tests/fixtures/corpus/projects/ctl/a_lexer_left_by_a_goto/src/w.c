#include "w.h"
#include <string.h>

static int is_digit(int c) { return c >= '0' && c <= '9'; }
static const struct keyword { const char *text; enum token tok; } keywords[] = {
    { "if", T_IF }, { "do", T_DO },
};

static int is_word(int c) { return is_digit(c) || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_'; }

enum token lex(const char **in, char *text, size_t room)
{
    const char *s = *in;
    size_t n = 0;
    enum token t;

    while (*s == ' ' || *s == '\t')
        ++s;
    if (*s == '\0') {
        t = T_EOF;
    } else if (is_digit((unsigned char)*s)) {
        t = T_NUMBER;
        while (is_digit((unsigned char)*s)) {
            if (n + 1 >= room)
                goto too_long;
            text[n++] = *s++;
        }
    } else if (is_word((unsigned char)*s)) {
        t = T_NAME;
        do {
            if (n + 1 >= room)
                goto too_long;
            text[n++] = *s++;
        } while (is_word((unsigned char)*s));
        text[n] = '\0';
        for (size_t i = 0; i < sizeof(keywords) / sizeof(*keywords); i++)
            if (strcmp(keywords[i].text, text) == 0) {
                t = keywords[i].tok;
                break;
            }
    } else {
        t = T_PUNCT;
        text[n++] = *s++;
    }
    text[n] = '\0';
    *in = s;
    return t;
too_long:
    text[0] = '\0';
    *in = s;
    return T_ERROR;
}
