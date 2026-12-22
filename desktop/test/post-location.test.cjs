// SPDX-License-Identifier: GPL-3.0-or-later
const {test}=require('node:test'),assert=require('node:assert/strict');
const {patch,pmLocationId}=require('../../patches/postiz/post-location.js');
const fixture="const body = {\n message: firstPost.message,\n published: true,\n};";
const body=(source,settings)=>new Function('firstPost',source+'\nreturn body;')({message:'hi',settings});
test('a Facebook post carries its place, and one without a location is unchanged',()=>{
 const source=patch('facebook',fixture);
 assert.deepEqual(body(source,{location_id:'123456'}),{message:'hi',place:'123456',published:true});
 assert.deepEqual(body(source,{}),{message:'hi',published:true});
 assert.equal(patch('facebook',source),source);
});
test('stories and malformed IDs never produce a location',()=>{
 assert.equal(pmLocationId({location_id:'123456',post_type:'story'}),'');
 for(const id of ['1&x=2','Quito','12',null,undefined])assert.equal(pmLocationId({location_id:id}),'');
});
test('changed upstream code is refused instead of partly patched',()=>{
 for(const provider of ['instagram','facebook','threads'])assert.throws(()=>patch(provider,'changed upstream code'),/expected 1 match/);
});
