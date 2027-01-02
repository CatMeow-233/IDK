#include "w.h"
#include <stdarg.h>
#include <string.h>
static void add(const char *text, ...)
{
    va_list more;
    va_start(more, text);
    strcat(va_arg(more, char *), text);
    va_end(more);
}
int w_name(struct w_card *card, const char *text)
{
    void (*run)(const char *, ...) = add;
    run(text, card->name);
    return 1;
}
