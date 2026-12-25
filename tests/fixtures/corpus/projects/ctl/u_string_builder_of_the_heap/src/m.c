#include <stdlib.h>
#include <string.h>
#include "m.h"

void sb_init(struct strbuf *sb)
{
    sb->data = NULL;
    sb->len = 0;
    sb->cap = 0;
}

void sb_free(struct strbuf *sb)
{
    free(sb->data);
    sb_init(sb);
}

struct strbuf *sb_new(void)
{
    struct strbuf *sb = malloc(sizeof *sb);

    if (sb != NULL)
        sb_init(sb);
    return sb;
}

static bool sb_reserve(struct strbuf *sb, size_t extra)
{
    size_t need = sb->len + extra + 1;
    size_t cap = sb->cap ? sb->cap : 8;
    char *data;

    if (need <= sb->cap)
        return true;
    while (cap < need)
        cap *= 2;
    data = realloc(sb->data, cap);
    if (data == NULL)
        return false;
    sb->data = data;
    sb->cap = cap;
    return true;
}

bool sb_append(struct strbuf *sb, const char *text)
{
    size_t n = strlen(text);

    if (!sb_reserve(sb, n))
        return false;
    memcpy(sb->data + sb->len, text, n + 1);
    sb->len += n;
    return true;
}

bool sb_append_char(struct strbuf *sb, char c)
{
    if (!sb_reserve(sb, 1))
        return false;
    sb->data[sb->len++] = c;
    sb->data[sb->len] = '\0';
    return true;
}

bool sb_append_uint(struct strbuf *sb, unsigned value)
{
    char digits[11];
    size_t i = sizeof digits - 1;

    digits[i] = '\0';
    do {
        digits[--i] = (char)('0' + value % 10);
        value /= 10;
    } while (value != 0);
    return sb_append(sb, digits + i);
}
