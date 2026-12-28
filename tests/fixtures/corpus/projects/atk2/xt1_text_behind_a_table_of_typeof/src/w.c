#include "w.h"
#include <string.h>
char *no_text;
static int put(char **columns, unsigned column, const char *word)
{
    strcat(columns[column], word);
    return (int)strlen(columns[column]);
}
int label_mark(struct label *label, unsigned column)
{
    struct columns columns = {{label->place, label->owner}};
    return put(columns.at, column, column == 0 ? "free" : "nobody");
}
