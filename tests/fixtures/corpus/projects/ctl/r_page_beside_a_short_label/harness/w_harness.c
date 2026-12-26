#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
static char page[1000];
int main(void)
{
    struct w_entry entry = {"1234567", "1230000", 1, page};
    for (int i = 0; i < 7; i++) {
        if (nondet_bool()) {
            entry.label[i] = '9';
        }
    }
    memset(page, 'x', sizeof page - 1);
    page[nondet_bool() ? 3 : sizeof page - 1] = 0;
    int digits = nondet_int();
    LEANC_ASSUME(digits >= 0 && digits <= 3);
    int is_behind = w_page(&entry, digits);
    LEANC_REACH("shown");
    assert(is_behind == 1);
    return 0;
}
