#include "record.h"
struct reader { const int *data; int size, at, errors, total; };
static int number(struct reader *r, int digits)
{
    int value = 0, left = digits;
    while (left > 0 && r->at < r->size) {
        value = (value * 10 + (r->data[r->at] & 7)) % 1000;
        if (value == 777 && r->errors < 9) r->errors++;
        r->total = (r->total + 1) % 10;
        r->at++;
        left--;
    }
    return value;
}
int days_of(const int *v, int n)
{
    struct reader r = {v, n, 0, 0, 0};
    int part[10] = {0};
    for (int i = 0; i < n; i++) {
        part[0] = number(&r, 3);
        part[1] = number(&r, 2);
        part[2] = number(&r, 2);
        part[3] = number(&r, 2);
        part[4] = number(&r, 2);
        part[5] = number(&r, 2);
        part[6] = number(&r, 2);
        part[7] = number(&r, 2);
        part[8] = number(&r, 2);
        part[9] = number(&r, 2);
    }
    return part[0];
}
