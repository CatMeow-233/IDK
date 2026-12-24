#include <assert.h>

#include "leanc.h"
#include "mat3.h"

int main(void)
{
    mat3 a;
    mat3 id = mat3_identity();
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 3; j++) {
            a.m[i][j] = nondet_int32_t();
            LEANC_ASSUME(a.m[i][j] >= -1000 && a.m[i][j] <= 1000);
        }
    }
    mat3 r = mat3_mul(a, id);
    mat3 l = mat3_mul(id, a);
    mat3 t = mat3_transpose(mat3_transpose(a));
    LEANC_REACH("after_call");
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 3; j++) {
            assert(r.m[i][j] == a.m[i][j]);
            assert(l.m[i][j] == a.m[i][j]);
            assert(t.m[i][j] == a.m[i][j]);
        }
    }
    return 0;
}
