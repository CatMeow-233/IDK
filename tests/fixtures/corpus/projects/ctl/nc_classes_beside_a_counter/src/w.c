#include "w.h"
#include <ctype.h>
#include <stdlib.h>
static int w_next(struct w_line *line, const char *text)
{
    return (unsigned char)text[line->at++];
}
size_t w_read(struct w_line *line, const char *text, size_t size)
{
    while (line->at < size) {
        if (isdigit(w_next(line, text)))
            line->digits++;
    }
    return line->at;
}
void w_marks(struct w_line *line, const char *text)
{
    for (; *text != 0 && line->used < W_ROOM; text++)
        line->marks[line->used++] = isupper((unsigned char)*text) ? *text : (char)toupper((unsigned char)*text);
}
void w_values(struct w_line *line, const char *text)
{
    char *end;
    line->values[line->count] = strtol(text, &end, 10);
    line->values[line->count + 1] = strtol(end, NULL, 10);
    if (strtol(end, NULL, 10) >= line->values[line->count])
        line->count += 2;
}
int w_unit(const struct w_line *line, int is_long)
{
    return atoi(is_long ? line->unit : "7") + atoi(line->unit + 1);
}
