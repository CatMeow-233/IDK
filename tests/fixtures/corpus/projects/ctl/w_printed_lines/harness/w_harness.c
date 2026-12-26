#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_record record = {"ab", {{""}, {""}}, nondet_int(), nondet_uchar(), {'x', 'y', 'z'}};
    int value = nondet_int();
    LEANC_ASSUME(record.id >= 0 && record.id <= 9999 && record.length <= 3 && value >= 0 && value <= 9999);
    int length = w_print(&record, value);
    LEANC_REACH("printed");
    assert(length >= 2 && length <= 5 && strlen(record.name) == 2 + (size_t)length && record.name[2] == '#');
    assert(record.cells[0].text[4] == '0' + value % 10 && record.cells[1].text[5] == 0);
    assert(record.cells[0].text[0] == '+' && record.cells[1].text[0] == (value == 0 ? '+' : '-'));
    return 0;
}
