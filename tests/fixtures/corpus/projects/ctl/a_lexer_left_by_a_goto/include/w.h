#ifndef LEX_H
#define LEX_H
#include <stddef.h>
enum token { T_EOF, T_NAME, T_NUMBER, T_IF, T_DO, T_PUNCT, T_ERROR };
enum token lex(const char **in, char *text, size_t room);
#endif
