#ifndef M_H
#define M_H
#include <stdbool.h>
#include <stddef.h>
struct strbuf {
    char *data;
    size_t len;
    size_t cap;
};
struct strbuf *sb_new(void);
void sb_init(struct strbuf *sb);
void sb_free(struct strbuf *sb);
bool sb_append(struct strbuf *sb, const char *text);
bool sb_append_char(struct strbuf *sb, char c);
bool sb_append_uint(struct strbuf *sb, unsigned value);
#endif
