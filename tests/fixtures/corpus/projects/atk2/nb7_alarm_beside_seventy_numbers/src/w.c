#include "w.h"

static const double limits[3] = {10.0, 250.0, 1e300 * 1e300};
static unsigned mixed(unsigned key)
{
    key = (key ^ key >> 16) * 0x85ebca6bu;
    key = (key ^ key >> 13) * 0xc2b2ae35u;
    return key ^ key >> 16;
}
static unsigned below(unsigned plan, unsigned last)
{
    union { double value; unsigned long bits; } change;
    change.value = limits[plan] - limits[last];
    return (unsigned)(change.bits >> 63);
}
static _Bool is_known(unsigned char op)
{
    return op == 3 || op == 5 || op == 7 || op == 9 || op == 11 || op == 13 ||
           op == 15 || op == 17 || op == 19 || op == 21 || op == 23 || op == 25 ||
           op == 27 || op == 29 || op == 31 || op == 33 || op == 35 || op == 37 ||
           op == 39 || op == 41 || op == 43 || op == 45 || op == 47 || op == 49 ||
           op == 51 || op == 53 || op == 55 || op == 57 || op == 59 || op == 61 ||
           op == 63 || op == 65 || op == 67 || op == 69 || op == 71 || op == 73 ||
           op == 75 || op == 77 || op == 79 || op == 81 || op == 83 || op == 85 ||
           op == 87 || op == 89 || op == 91 || op == 93 || op == 95 || op == 97 ||
           op == 99 || op == 101 || op == 103 || op == 105 || op == 107 || op == 109 ||
           op == 111 || op == 113 || op == 115 || op == 117 || op == 119 || op == 121 ||
           op == 123 || op == 125 || op == 127 || op == 129 || op == 131 || op == 133 ||
           op == 135 || op == 137 || op == 139 || op == 141 || op == 143 || op == 145;
}
unsigned w_alarm(unsigned plan, unsigned last, unsigned key, unsigned char op, unsigned mode)
{
    if (mode == 0) {
        if (plan == 2 && mixed(key) == 0x1234abcdu) return 2 * below(plan, last);
        return 0;
    }
    return mode == 1 && is_known(op);
}
