#ifndef W_H
#define W_H
#include <stddef.h>
enum { W_ROOM = 4 };
struct w_line { char marks[W_ROOM]; size_t used; long values[W_ROOM]; size_t count; size_t at; int digits; char unit[4]; };
void w_marks(struct w_line *line, const char *text);
void w_values(struct w_line *line, const char *text);
int w_unit(const struct w_line *line, int is_long);
size_t w_read(struct w_line *line, const char *text, size_t size);
#endif
