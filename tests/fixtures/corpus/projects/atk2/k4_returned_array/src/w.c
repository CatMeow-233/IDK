#include "w.h"
struct w_name { int text[4]; };
static struct w_name w_make(int first)
{
    struct w_name name = {{first, 1, 2, 3}};
    return name;
}
int w_keep(unsigned level)
{
    if (level * 2654435761u != 77777u)
        return 7;
    const int *kept = w_make(7).text;
    return kept[0];
}
