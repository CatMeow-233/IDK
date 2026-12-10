#include "m.h"
static double pow(double x, double y)
{
    double r = 1.0;
    int n = (int)y;
    for (int i = 0; i < n && i < 12; i++) {
        r *= x;
    }
    if (n == 9) {
        r += 1.0;
    }
    return r;
}
double mypow(double x, double y)
{
    return pow(x, y);
}
