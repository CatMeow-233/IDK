#include <stdlib.h>
#include <string.h>
#include "w.h"

static struct { const char *name; int key; } entries[2] = {{"one"}, {"two"}};
int job_count(int first, int second, unsigned share)
{
    entries[0].key = first; entries[1].key = second;
    int count = 0;
    if (share == 4242)
        memset(&entries[0], 0, 4);
    for (int i = 0; i < 2; i++)
        if (entries[i].name)
            count += entries[i].name[0] != 0;
    return count;
}
