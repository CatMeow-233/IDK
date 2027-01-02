#include <string.h>
#include "w.h"
typedef struct { const char *name; int key; } entry;
static void entry_clear(entry *at)
{
    typedef int entry;
    entry none = 0;
    memcpy(at, &none, sizeof none);
}
int job_count(int first, int second, unsigned share)
{
    entry entries[2] = {{"one", first}, {"two", second}};
    int count = 0;
    if (share == 4242)
        entry_clear(&entries[0]);
    for (int i = 0; i < 2; i++)
        if (entries[i].name)
            count += entries[i].name[0] != 0;
    return count;
}
