#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_record record = {"", "record"};
    for (int i = 0; i < 4; i++) record.code[i] = nondet_char();
    int length = w_label(&record);
    LEANC_REACH("printed");
    assert(length >= 0 && length < 16);
    return 0;
}
