#include "w.h"
#include <string.h>
static struct w_value shown;
static char *const parts[] = {shown.text, shown.unit};
static void add(int part, const char *text)
{
    strncat(parts[part], text, sizeof shown.text);
}
int w_show(struct w_value *value, const char *name, const char *unit)
{
    shown = *value;
    add(0, name);
    add(1, unit);
    *value = shown;
    return (int)strlen(shown.text);
}
