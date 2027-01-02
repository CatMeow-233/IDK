#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    struct w_report report;
    const unsigned char raw[W_RAW] = {7, 171};
    if (w_report(&report, "boiler", raw, -40) != 7) {
        return 1;
    }
    return strcmp(report.name, "boile") || strcmp(report.raw, "07ab") || strcmp(report.text, "-40, +7");
}
