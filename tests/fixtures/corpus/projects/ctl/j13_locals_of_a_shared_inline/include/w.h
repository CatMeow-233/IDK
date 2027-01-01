#ifndef W_H
#define W_H
struct w_pair { int left; int right; };
inline int w_larger(int a, int b)
{
    struct w_pair pair;
    const int *at;
    pair.left = a;
    pair.right = b;
    at = pair.left > pair.right ? &pair.left : &pair.right;
    return *at;
}
int w_best(const int *a, int n);
#endif
