"""Advanced-protection test package.

LA-1272: this initializer deliberately imports nothing.  The previous
eager re-export of every test module executed all of them at package-import
time: one broken optional dependency poisoned collection of the entire
package and made discovery order-dependent.
"""
