#include "w.h"
#include <string.h>
void w_name(struct w_setting *setting, const char *name, size_t length)
{
    if (length >= sizeof setting->name)
        length = sizeof setting->name - 1;
    memcpy(setting->name, name, length);
    setting->name[length] = '\0';
}
static int read_number(const char *text, int *number)
{
    if (*text < '0' || *text > '9')
        return -1;
    *number = 0;
    for (; *text >= '0' && *text <= '9'; text++)
        *number = *number * 10 + (*text - '0');
    return 0;
}
int w_set(struct w_setting *settings, const char *name, const char *text)
{
    for (; settings != NULL; settings = settings->next)
        if (strcmp(settings->name, name) == 0)
            return read_number(text, &settings->value);
    return -2;
}
