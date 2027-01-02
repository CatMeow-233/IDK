#include "w.h"
#include <string.h>
struct slot { char *text, *key, *value; };
int w_run(union w_value *value, const char *text)
{
    struct slot slot = {value->text, value->pair.key, value->pair.value};
    strcpy(slot.text, "a long text");
    int length = (int)strlen(slot.text);
    strcpy(slot.key, text);
    strcpy(slot.value, "value");
    return length;
}
