#include "w.h"
#include <string.h>

int main(void)
{
    struct entry entry = {"", 7, "abc"};
    mark_entry(&entry);
    return strcmp(entry.mark, "abc") != 0 || entry.seen != 7;
}
