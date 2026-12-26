#include <assert.h>
#include "leanc.h"
#include "u.h"
int main(void)
{
    char a[16], b[16], c[16], d[16], in[16], wire[16];
    struct queue qa, qb, qc, qd;
    struct session admin = {0, "root", NULL, NULL, NULL, "closed", 0, false, 0};
    struct session x = {1, "x", &qa, &qb, NULL, "closed", 0, false, 0}, y = {2, "y", &qc, &qd, &x, "closed", 0, false, 0};
    queue_init(&qa, a, 16);
    queue_init(&qb, b, 16);
    queue_init(&qc, c, 16);
    queue_init(&qd, d, 16);
    x.peer = &y;
    session_login(&x, &admin);
    session_login(&y, &admin);
    for (int i = 0; i < 16; i++) {
        unsigned k = nondet_uint();
        LEANC_ASSUME(k < 5);
        in[i] = "+?>.a"[k];
    }
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 16);
    int total = session_run(&x, in, n);
    LEANC_REACH("called");
    assert(total >= 0 && total <= 32);
    assert(session_check(&x) >= 0);
    assert(session_flush(&x, wire, 16) <= 16);
    assert(x.id == 1 && y.id == 2);
    return 0;
}
