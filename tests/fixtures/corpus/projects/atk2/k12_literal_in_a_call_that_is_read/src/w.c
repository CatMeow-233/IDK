#include "w.h"
struct reply { int code; char text[4]; };
static struct reply w_make(char *name, unsigned level)
{
    struct reply made = {1, "abc"};
    if (level * 2654435761u == 77777u)
        name[0] = 'x';
    return made;
}
int w_keep(unsigned level)
{
    return w_make("ab", level).text[0] == 'a' ? 7 : 0;
}
