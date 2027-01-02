#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_report report;
    char name[8] = {nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), 0};
    unsigned char raw[W_RAW] = {nondet_uchar(), nondet_uchar()};
    int value = nondet_int();
    int length = w_report(&report, name, raw, value);
    LEANC_REACH("reported");
    assert(strlen(report.name) <= 5 && report.name[0] == name[0]);
    assert(strlen(report.raw) == 4 && report.raw[3] == "0123456789abcdef"[raw[1] % 16]);
    assert(length == -1 || (length >= 6 && length <= 13 && report.text[length] == 0));
    assert(length != 6 || report.text[1] == '0' + (value < 0 ? -value : value));
    assert(length != -1 || value <= -1000000 || value >= 1000000);
    return 0;
}
