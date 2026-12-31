#include <string.h>
#include "w.h"
struct entry { int key; const char *name; };
int job_count(int first, int second, unsigned share)
{
    struct entry table[2] = {{first, "a"}, {second, "b"}};
    if (share == 4242)
        memset(&table, 0, 12);
    return table[0].name ? table[0].name[0] == 'a' : 0;
}
