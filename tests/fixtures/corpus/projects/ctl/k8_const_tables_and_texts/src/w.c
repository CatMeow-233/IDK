#include <string.h>
#include "w.h"
size_t w_day(char *out, unsigned k)
{
    static const char separators[] = " .";
    const struct w_day *day = w_days;
    while (day->number != k)
        if (day++ == &w_days[2])
            return 0;
    char *end = w_put(out, day->name, 3);
    *end = '\0';
    char *found = strchr(out, separators[1]);
    if (found != NULL)
        *found = separators[0];
    return (size_t)(end - out);
}
