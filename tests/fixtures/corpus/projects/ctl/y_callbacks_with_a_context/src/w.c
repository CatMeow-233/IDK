#include "w.h"
#include <string.h>
struct context { char *text; int joined; };
static const char *const comma = {","};
static void join(void *context, const char *name)
{
    struct context *to = context;
    strcat(to->text, name);
    strcat(to->text, comma);
    to->joined++;
}
static void each(const struct w_names *names, void (*visit)(void *, const char *), void *context)
{
    for (int i = 0; i < names->count; i++) {
        visit(context, names->name[i]);
    }
}
int w_join(struct w_line *line, const struct w_names *names)
{
    struct context context = {line->text, 0};
    line->text[0] = 0;
    each(names, join, &context);
    line->joined = context.joined;
    return context.joined;
}
