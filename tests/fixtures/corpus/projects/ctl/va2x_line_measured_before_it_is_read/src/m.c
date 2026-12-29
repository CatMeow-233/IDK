#include <stdarg.h>
#include "m.h"

static int width_of(const char *format, va_list list)
{
    int width = 0;
    for (; *format != '\0'; format++) {
        if (*format == 'd')
            width += va_arg(list, int) > 9 ? 2 : 1;
        else if (*format == 'f')
            width += va_arg(list, double) >= 10 ? 4 : 3;
        else if (*format == 's')
            for (const char *text = va_arg(list, const char *); *text != '\0'; text++)
                width++;
    }
    return width;
}

static int first_of(const char *format, va_list list)
{
    return *format == 'd' ? va_arg(list, int) : -1;
}

static int line(const char *format, ...)
{
    va_list list;
    va_start(list, format);
    va_list again;
    va_copy(again, list);
    int width = first_of(format, list);
    width += width_of(format, again);
    va_end(again);
    va_end(list);
    return width;
}

int report(int count, float level, _Bool loud)
{
    return line("ds", count, loud ? "on" : "off") * 100 + line("dfd", (short)count, level, loud);
}
