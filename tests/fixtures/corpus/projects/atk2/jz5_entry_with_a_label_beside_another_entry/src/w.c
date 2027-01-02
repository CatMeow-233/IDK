#include <string.h>
#include "w.h"
struct label { const char *text; int length; };
typedef struct { struct label label; int key; } entry;
static void entry_clear(entry *at)
{
    typedef struct { int from; } entry;
    memset(at, 0, sizeof(entry));
}
int job_count(int first, int second, unsigned share)
{
    entry entries[2] = {{{"one", 3}, first}, {{"two", 3}, second}};
    int count = 0;
    if (share == 4242)
        entry_clear(&entries[0]);
    for (int i = 0; i < 2; i++)
        if (entries[i].label.text)
            count += entries[i].label.text[0] != 0;
    return count;
}
