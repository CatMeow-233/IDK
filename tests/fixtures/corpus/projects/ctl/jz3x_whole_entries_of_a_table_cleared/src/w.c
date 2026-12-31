#include <string.h>
#include "w.h"
typedef struct { const char *name; int key; } entry;
static void entry_clear(entry (*at)[2])
{
    memset(at, 0, sizeof *at);
    memset(at, 0, sizeof **at);
    memset((entry *)at + 1, 0, sizeof(const char *));
}
int job_count(int first, int second, unsigned share)
{
    entry entries[2] = {{"one", first}, {"two", second}};
    int count = 0;
    if (share == 4242)
        entry_clear(&entries);
    for (int i = 0; i < 2; i++)
        if (entries[i].name)
            count += entries[i].name[0] != 0;
    return count;
}
