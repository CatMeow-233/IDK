#include "w.h"
#include <stdio.h>
#include <string.h>
#define W_LOG(...) fprintf(stderr, __VA_ARGS__)
static void w_hex(char out[2 * W_RAW + 1], const unsigned char *raw)
{
    for (size_t i = 0; i < W_RAW; i++) {
        sprintf(out + 2 * i, "%02x", raw[i]);
    }
}
int w_report(struct w_report *report, const char *name, const unsigned char *raw, int value)
{
    snprintf(report->name, sizeof report->name, "%s", name);
    w_hex(report->raw, raw);
    size_t used = 0;
    for (int i = 0; i < 2; i++) {
        int n = snprintf(report->text + used, sizeof report->text - used, "%s%+d", i ? ", " : "", i ? raw[0] : value);
        if (n < 0 || (size_t)n >= sizeof report->text - used) {
            W_LOG("%s: %.*s is cut\n", report->name, (int)used, report->text);
            return -1;
        }
        used += (size_t)n;
    }
    printf("%-6s %s %s\n", report->name, report->raw, report->text);
    fputc('.', stdout);
    putc('\n', stderr);
    return (int)used;
}
