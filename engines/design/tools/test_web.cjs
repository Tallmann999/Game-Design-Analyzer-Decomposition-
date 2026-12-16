/* Optional Playwright smoke test. Run only on a fresh synthetic test_v2.fixture output. */
const path=require('node:path'),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
const playwright=require('playwright');
async function main(){
 const root=path.resolve(process.argv[2]);
 const url=(s)=>pathToFileURL(path.resolve(root,s)).href;
 const browser=await playwright.chromium.launch({executablePath:process.env.CHROME_BIN||undefined,headless:true,args:['--disable-background-networking','--disable-sync','--disable-extensions']});
 try{
  for(const [w,h] of [[1440,940],[390,844]]){
   const page=await browser.newPage({viewport:{width:w,height:h},acceptDownloads:true});
   const errors=[];
   page.setDefaultTimeout(5000);
   page.on('pageerror',err=>errors.push(err.message));
   page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
   page.on('dialog',d=>d.accept('Моя метка'));
   const view=async name=>{
     await page.screenshot({path:path.resolve(root,name+w+'.png'),fullPage:false});
     const size=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);
     assert.ok(size[0]<=size[1]+1,name+' '+size.join('/'))
   };
   await page.goto(url('index.html'));await view('gallery');
   assert.equal(await page.locator('.card').count(),10);
   await page.getByRole('searchbox').fill('icon_5');
   assert.equal(await page.locator('.card').count(),1);
   await page.locator('.card').first().click();await page.locator('#large').evaluate(im=>im.decode());
   await page.locator('#close').click();
   await page.locator('[data-key="ui"]').click();await page.locator('.pin').first().waitFor();
   assert.equal(await page.locator('.pin').count(),2);await view('screen');
   await page.getByText('Разметить',{exact:true}).click();
   await page.locator('.picture img').click();assert.equal(await page.locator('.pin').count(),3);
   const download=page.waitForEvent('download');await page.getByText('Скачать CSV экрана').click();let file=await download;
   assert.ok(file.suggestedFilename().endsWith('.csv'));await file.delete();
   await page.getByText('Убрать последнюю').click();
   await page.locator('[data-key="maps"]').click();await page.locator('.picture img').evaluate(im=>im.decode());await view('map');
   await page.goto(url('Экран и зоны.html'));await page.waitForSelector('.pin');
   await page.locator('#mechanics').click();await view('mechanics');
   await page.getByRole('searchbox').fill('Уникальный');assert.equal(await page.locator('article:visible').count(),1);
   await page.locator('article:visible a').click();await page.getByText('Изменение Б',{exact:false}).first().waitFor();await view('single');
   await page.goto(url('Концепт.html'));await view('concept');
   await page.goto(url('Данные.html'));await page.waitForSelector('table tr');await view('data');
   assert.deepEqual(errors,[]);await page.close();console.log('OK',w,h)
  }
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1});

