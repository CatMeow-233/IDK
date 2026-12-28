#include "w.h"
#include <string.h>

static char *(*const copy)(char *, const char *) = strcpy;

void mark_entry(struct entry *entry)
{
    copy(entry->mark, entry->word);
}
